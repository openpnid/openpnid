"""0.15.98: the request checks of the dashboard (webui/guard.py) — Host, Origin / Referer, body size, safety headers — the
refusal of a network address without a login, and the end of the sessions of a user whose password was removed or set
again. The dashboard here opens on the project chooser only (no project needed)."""

import http.client
import threading
import time
import unittest

import support  # noqa: F401  (temporary XDG folders before importing OpenPnID)

from openpnid.webui import auth, guard, server


class Policy(unittest.TestCase):
    def test_hosts(self):
        p = guard.Policy("127.0.0.1")
        for h in ("127.0.0.1:8015", "localhost:8015", "[::1]:8015", "LOCALHOST:8015"):
            self.assertTrue(p.host_ok(h, 8015), h)
        for h in ("127.0.0.1:9999", "evil.example:8015", "", None, "127.0.0.1.evil.example:8015"):
            self.assertFalse(p.host_ok(h, 8015), h)
        p = guard.Policy("127.0.0.1", ["pid.example.org", "other.example.org:8443"])
        self.assertTrue(p.host_ok("pid.example.org", 8015))
        self.assertTrue(p.host_ok("pid.example.org:443", 8015))
        self.assertTrue(p.host_ok("other.example.org:8443", 8015))
        self.assertFalse(p.host_ok("other.example.org:9000", 8015))

    def test_origin(self):
        p = guard.Policy("127.0.0.1", ["pid.example.org"])
        h = "127.0.0.1:8015"
        self.assertTrue(p.same_origin({}, h, 8015))
        self.assertTrue(p.same_origin({"Origin": "http://127.0.0.1:8015"}, h, 8015))
        self.assertTrue(p.same_origin({"Referer": "http://127.0.0.1:8015/p/X/model"}, h, 8015))
        self.assertTrue(p.same_origin({"Origin": "https://pid.example.org"}, h, 8015))      # a proxy that rewrites Host
        self.assertFalse(p.same_origin({"Origin": "null"}, h, 8015))
        self.assertFalse(p.same_origin({"Origin": "http://evil.example"}, h, 8015))
        self.assertFalse(p.same_origin({"Origin": "http://127.0.0.1:9999"}, h, 8015))
        self.assertFalse(p.same_origin({"Referer": "https://evil.example/page"}, h, 8015))

    def test_body(self):
        self.assertEqual(guard.body_status({"Content-Length": "10"}), 0)
        self.assertEqual(guard.body_status({}), 411)
        self.assertEqual(guard.body_status({"Content-Length": "x"}), 400)
        self.assertEqual(guard.body_status({"Content-Length": str(guard.MAX_BODY + 1)}), 413)


class Dashboard(unittest.TestCase):
    def setUp(self):
        from http.server import ThreadingHTTPServer
        server.Handler.apps = {}
        server.Handler.default_code = None
        server.Handler.policy = None
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.Handler.auth = False

    def req(self, method, path, headers=None, body=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        con.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        hdrs = {"Host": f"127.0.0.1:{self.port}"}
        hdrs.update(headers or {})
        if body is not None and "Content-Length" not in hdrs:
            hdrs["Content-Length"] = str(len(body))
        for k, v in hdrs.items():
            if v is not None:
                con.putheader(k, v)
        con.endheaders(body.encode("utf-8") if body is not None else None)
        r = con.getresponse()
        out = (r.status, dict(r.getheaders()), r.read().decode("utf-8", "replace"))
        con.close()
        return out

    def test_headers_on_every_response(self):
        status, h, _b = self.req("GET", "/projects")
        self.assertEqual(status, 200)
        self.assertEqual(h.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(h.get("X-Frame-Options"), "DENY")
        self.assertEqual(h.get("Referrer-Policy"), "same-origin")
        self.assertIn("frame-ancestors 'none'", h.get("Content-Security-Policy", ""))
        status, h, _b = self.req("GET", "/static/chooser.js")
        self.assertEqual(h.get("X-Content-Type-Options"), "nosniff")

    def test_host(self):
        status, _h, body = self.req("GET", "/projects", {"Host": "evil.example:%d" % self.port})
        self.assertEqual(status, 403)
        self.assertIn("--allowed-host", body)
        self.assertEqual(self.req("GET", "/projects", {"Host": f"localhost:{self.port}"})[0], 200)
        server.Handler.policy = guard.Policy("127.0.0.1", ["pid.example.org"])
        self.assertEqual(self.req("GET", "/projects", {"Host": "pid.example.org"})[0], 200)

    def test_post_from_another_site(self):
        status, _h, body = self.req("POST", "/forget", {"Origin": "http://evil.example",
                                                        "Content-Type": "application/x-www-form-urlencoded"}, "code=NONE")
        self.assertEqual(status, 403)
        self.assertIn("another site", body)
        status, _h, _b = self.req("POST", "/forget", {"Referer": "http://evil.example/x",
                                                      "Content-Type": "application/x-www-form-urlencoded"}, "code=NONE")
        self.assertEqual(status, 403)
        status, _h, _b = self.req("POST", "/forget", {"Origin": "null"}, "code=NONE")
        self.assertEqual(status, 403)
        # what a browser on the dashboard sends: same Origin, same Referer
        status, h, _b = self.req("POST", "/forget", {"Origin": f"http://127.0.0.1:{self.port}",
                                                     "Referer": f"http://127.0.0.1:{self.port}/projects",
                                                     "Content-Type": "application/x-www-form-urlencoded"}, "code=NONE")
        self.assertEqual(status, 303)

    def test_body_size(self):
        status, _h, _b = self.req("POST", "/forget", {"Content-Length": str(guard.MAX_BODY + 1)})
        self.assertEqual(status, 413)
        status, _h, _b = self.req("POST", "/forget", {})
        self.assertEqual(status, 411)

    def test_login_refused_from_another_site(self):
        server.Handler.auth = True
        status, _h, _b = self.req("POST", "/login", {"Origin": "http://evil.example"}, "user=a&password=b")
        self.assertEqual(status, 403)


class Network(unittest.TestCase):
    def test_network_without_login_refused(self):
        with self.assertRaises(SystemExit) as cm:
            server.serve(None, 0, "0.0.0.0", use_auth=False)
        self.assertIn("--network-without-login", str(cm.exception))


class Sessions(unittest.TestCase):
    def tearDown(self):
        auth.delete_user("guard-a")

    def test_removed_or_new_password_ends_sessions(self):
        auth.set_password("guard-a", "first-pass-1")
        tok = auth.login("guard-a")
        self.assertEqual(auth.who(tok), "guard-a")
        time.sleep(0.01)
        auth.set_password("guard-a", "second-pass-2")
        self.assertIsNone(auth.who(tok))
        tok = auth.login("guard-a")
        self.assertEqual(auth.who(tok), "guard-a")
        # removed in another process: only the file changes, the session in memory stays until who() looks
        data = auth._load()
        del data["users"]["guard-a"]
        auth._save(data)
        self.assertIsNone(auth.who(tok))

    def test_unknown_user_takes_as_long(self):
        auth.set_password("guard-a", "first-pass-1")
        t0 = time.perf_counter()
        auth.check("guard-a", "wrong-pass")
        known = time.perf_counter() - t0
        t0 = time.perf_counter()
        auth.check("nobody-here", "wrong-pass")
        unknown = time.perf_counter() - t0
        self.assertGreater(unknown, known * 0.3)


if __name__ == "__main__":
    unittest.main()
