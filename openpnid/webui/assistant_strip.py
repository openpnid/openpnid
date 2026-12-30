"""0.15.92 (point 70, B) — the assistant strip at the bottom of every page of the dashboard: what an AI is doing on the project, live
(its last operations with the changes, the Undo of its session), the proposals and requests that wait for the user (Accept / Reject),
the suggestions it wrote, and the switch "the AI proposes, I accept". The data is ops/assistant.py; the page script static/assistant.js
(open or closed per browser, polling only while it is open, what the user has in front of them sent to the server)."""

from __future__ import annotations

import json
import re
from html import escape

from ..i18n import _
from ..ops import assistant as asst
from ..ops import requests as ai_rq


def E(s) -> str:
    return escape("" if s is None else str(s), quote=True)


CSS = """
#p15as{position:sticky;bottom:0;z-index:25;margin:14px 0 0;background:#fff;border-top:2px solid #0369a3;box-shadow:0 -2px 6px rgba(0,0,0,.12);font-size:13px}
#p15as[hidden]{display:none}#p15as .as-head{display:flex;gap:10px;align-items:center;padding:5px 16px;background:#eef6fb;cursor:pointer}
#p15as .as-head b{color:#0369a3}#p15as .as-badge{background:#a33e03;color:#fff;border-radius:9px;padding:0 7px;font-size:12px}
#p15as .as-head .as-sw{margin-left:auto}#p15as .as-body{max-height:38vh;overflow:auto;padding:6px 16px 10px}
#p15as.closed .as-body{display:none}#p15as .as-card{border:1px solid #d6dee3;border-left:4px solid #a33e03;border-radius:3px;padding:5px 9px;margin:5px 0;background:#fffaf5}
#p15as .as-card.sug{border-left-color:#0369a3;background:#f5fafd}#p15as .as-card ul{margin:3px 0 4px 18px;padding:0}
#p15as .as-card .btn{padding:2px 10px}#p15as table.as-feed{width:100%;font-size:12px}#p15as table.as-feed td{border:0;border-bottom:1px solid #eef1f3;padding:2px 6px}
#p15as tr.as-read td{color:#8a99a4}#p15as tr.as-err td.as-op{color:#a33e03}#p15as .as-note{color:#5a6a75;font-size:12px}
header a.as-link{border:1px solid rgba(255,255,255,.6);border-radius:3px;padding:0 5px}
#p15as .as-card.as-failed{border-left-color:#9aa5ad;background:#f3f4f5;color:#6b7780}#p15as .as-card.as-failed .as-why{color:#a33e03}
.as-batch{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:4px 0 6px}.as-batch .btn{padding:2px 10px}
.as-sel{margin:0 6px 0 0;vertical-align:middle}
"""


def texts() -> dict:
    return {"title": _("AI assistant"), "confirm_undo": _("Undo the whole session? The model files go back as they were when it started — "
                                                          "what you changed meanwhile in the dashboard is lost too."),
            "confirm_reject": _("Reject this? Nothing is changed."),
            "confirm_discard": _("Reject the {n} selected? Nothing is changed."), "none_selected": _("Tick at least one first.")}


def _when(ts: str) -> str:
    return str(ts or "").replace("T", " ")[11:16] or str(ts or "")


def _obj_link(o: str) -> str:
    k, _sep, v = o.partition("=")
    if k in ("tag", "item", "host", "target") and re.fullmatch(r"[A-Za-z0-9_.-]+", v or ""):
        return f"<a href='/goto-object?o={E(v)}'>{E(v)}</a>"
    if k == "equipment" and v.isdigit():
        return f"<a href='/goto-object?o=equipment:{E(v)}'>{E(_('equipment {n}').format(n=v))}</a>"
    if k == "typical" and re.fullmatch(r"[A-Za-z0-9_-]+", v or ""):
        return f"<a href='/goto-object?o=typical:{E(v)}'>{E(v)}</a>"
    return f"<span class='k'>{E(o)}</span>"


def _head(r: dict) -> str:
    n = int(r["id"])
    if r.get("kind") == "proposal":
        return _("Proposal {n} — {actor}, {when}: {op}").format(n=n, actor=r.get("actor", "?"), when=_when(r.get("asked")), op=r.get("op"))
    return _("Request {n} (it removes or takes back something) — {actor}, {when}: {op}").format(n=n, actor=r.get("actor", "?"), when=_when(r.get("asked")), op=r.get("op"))


def _dismiss(n: int, action: str) -> str:
    return (f"<form class='inline' method='post' action='{E(action)}'><button class='btn sec' "
            f"title='{E(_('it is closed as rejected: nothing is changed'))}'>{E(_('Dismiss'))}</button></form>")


def failed_card(r: dict, error: str, action: str, ahead: bool = False) -> str:
    """0.15.99: a proposal or request that cannot be carried out (any more): greyed, with the reason and only Dismiss. ahead = seen
    before anyone accepted it (the files of now); else it failed when it was accepted or approved."""
    n = int(r["id"])
    if ahead:
        why = _("It can no longer be carried out: {error}. The project changed after it was proposed.").format(error=error)
    else:
        why = _("Could not be carried out: {error}. The project changed after it was proposed.").format(error=error)
    items = "".join(f"<li>{E(c)}</li>" for c in (r.get("summary") or []))
    return (f"<div class='as-card as-failed' data-request='{n}' data-failed='1'>{select_box(n, 'as-batch')}<b>{E(_head(r))}</b>"
            f"<p class='as-note as-why'>{E(why)}</p><ul>{items}</ul>{_dismiss(n, action)}</div>")


def select_box(n: int, form: str) -> str:
    """0.16.36 (point 90bis): the box that puts proposal or request n in Approve selected / Discard selected (the form `form`)."""
    return (f"<input type='checkbox' class='as-sel' name='sel' value='{int(n)}' form='{E(form)}' data-batch-sel='{E(form)}' "
            f"aria-label='{E(_('select {n}').format(n=int(n)))}'>")


def batch_bar(form: str, action: str, count: int) -> str:
    """0.16.36 (point 90bis): Select all, Approve selected, Discard selected — above a list of more than one waiting proposal or request.
    The boxes of the cards belong to this form by their attribute form (the cards have forms of their own)."""
    if count < 2:
        return ""
    return (f"<div class='as-batch'><form id='{E(form)}' class='inline' method='post' action='{E(action)}' data-batch='{E(form)}'>"
            f"<label style='display:inline;font-weight:normal;margin:0'><input type='checkbox' data-batch-all='{E(form)}'> {E(_('Select all'))}</label> "
            f"<button class='btn' name='do' value='approve'>{E(_('Approve selected'))}</button> "
            f"<button class='btn sec' name='do' value='discard'>{E(_('Discard selected'))}</button> "
            f"<span class='as-note' data-batch-count='{E(form)}'>{E(_('{n} selected').format(n=0))}</span></form></div>")


def _waiting(root) -> str:
    """0.16.36 (point 90): the oldest first — the next to accept is always the first; the ones that failed after those waiting."""
    out = ""
    pending, failed = ai_rq.pending(root), ai_rq.failed(root)
    out += batch_bar("as-batch", "/assistant/batch", len(pending) + len(failed))
    later = ""
    for r in failed:
        later += failed_card(r, (r.get("error") or {}).get("message") or "?", f"/assistant/reject/{int(r['id'])}")
    for r in pending:
        n = int(r["id"])
        v = asst.view(root, r)
        if v.get("error"):
            later += failed_card(r, v["error"], f"/assistant/reject/{n}", ahead=True)
            continue
        note = ""
        if r.get("refreshed") or v.get("changed"):
            note = "<p class='as-note'>" + E(_("The project changed since it was proposed: these are the changes it makes now. Accept again if they are right.")) + "</p>"
        items = "".join(f"<li>{E(c)}</li>" for c in (v.get("summary") or [])) or f"<li>{E(_('(no change listed)'))}</li>"
        seen = f"<input type='hidden' name='seen' value='{E(v.get('stamp') or '')}'>" if v.get("changed") else ""
        out += (f"<div class='as-card' data-request='{n}'>{select_box(n, 'as-batch')}<b>{E(_head(r))}</b>{note}<ul>{items}</ul>"
                f"<form class='inline' method='post' action='/assistant/accept/{n}'>{seen}<button class='btn'>{E(_('Accept'))}</button></form> "
                f"<form class='inline' method='post' action='/assistant/reject/{n}' data-confirm='reject'><button class='btn sec'>{E(_('Reject'))}</button></form></div>")
    return out + later


def batch(root, user: str, what: str, ids) -> tuple[str, bool]:
    """0.16.36 (point 90bis): Approve selected / Discard selected of the strip and of the page Requests. Approve: in the order of the list
    (the oldest first), one at a time, each checked first as its own Accept (0.15.99) — one that fails or now does something else stays
    there with its reason, the others go on; a removal is approved as its own Approve would (a person's approval, never an AI's).
    Discard: each rejected (a failed one dismissed), nothing changed. (flash text, all well)."""
    ids = sorted({int(x) for x in ids if str(x).strip().isdigit()})
    if not ids:
        return _("Nothing was selected: tick the proposals first."), False
    known = {int(r["id"]): r for r in ai_rq.all_requests(root)}
    if what == "discard":
        done = []
        for n in ids:
            r = known.get(n)
            if r is None or r.get("status") not in ("pending", "failed"):
                continue
            ai_rq.reject(root, n, user)
            done.append(n)
        return _("{n} rejected or dismissed: {list}. Nothing was changed.").format(n=len(done), list=", ".join(str(x) for x in done) or "-"), True
    if what != "approve":
        raise ValueError(_("not found"))
    ok, lines, bad = [], [], []
    for n in ids:
        r = known.get(n)
        if r is None or r.get("status") != "pending":
            bad.append(_("{n}: not waiting (failed or closed) — Dismiss it, or leave it").format(n=n))
            continue
        res = asst.accept(root, n, user or "user")
        if res.get("ok"):
            ok.append(n)
            lines += list(res.get("changes", []))
        elif res.get("refreshed"):
            bad.append(_("{n}: the project changed since it was proposed and it would now do something else — check it and accept it again").format(n=n))
        else:
            bad.append(_("{n}: {error}").format(n=n, error=(res.get("error") or {}).get("message") or "?"))
    head = _("Approved {ok} of {all}: {list}.").format(ok=len(ok), all=len(ids), list=", ".join(str(x) for x in ok) or "-")
    tail = ([_("Not carried out ({n}):").format(n=len(bad))] + bad) if bad else []
    return "\n".join([head] + lines + tail), not bad


def _suggestions(root) -> str:
    out = ""
    for s in asst.open_suggestions(root):                  # 0.16.36 (point 90): the oldest first
        n = int(s["id"])
        about = f" · {_obj_link('tag=' + s['object'])}" if s.get("object") else ""
        acc = ""
        if s.get("request"):
            acc = (f"<form class='inline' method='post' action='/assistant/suggestion/{n}/accept'>"
                   f"<button class='btn'>{E(_('Accept proposal {n}').format(n=s['request']))}</button></form> ")
        out += (f"<div class='as-card sug' data-suggestion='{n}'><span class='k'>{E(_when(s.get('ts')))} {E(s.get('actor'))}</span>{about}"
                f"<p style='margin:3px 0'>{E(s.get('text'))}</p>{acc}"
                f"<form class='inline' method='post' action='/assistant/suggestion/{n}/close'><button class='btn sec'>{E(_('Close'))}</button></form></div>")
    return out


def _job(root, proposals: bool) -> str:
    """0.17.3: the authorised job — while it is active (until when, how much was written, Withdraw), the summary of the last one, and the
    form that gives a new one."""
    from ..ops import authorisation as au
    rec = au.last(root)
    out = ""
    if rec is not None:
        info = au.summary(root, rec)
        ops = ", ".join(f"{n} × {k}" for k, n in sorted(info["operations"].items(), key=lambda kv: (-kv[1], str(kv[0]))))
        lines = "".join(f"<li>{E(x)}</li>" for x in info["lines"][-200:])
        more = f"<details><summary>{E(_('what was written'))}: {E(ops)}</summary><ul>{lines}</ul></details>" if info["lines"] else ""
        active = rec.get("state") == "active"
        note = f" — {E(rec['note'])}" if rec.get("note") else ""
        button = (f" <form class='inline' method='post' action='/assistant/withdraw'><button class='btn'>{E(_('Withdraw it now'))}</button></form>" if active else "")
        style = "background:#fff6e0;border-color:#a33e03" if active else ""
        out += f"<div class='as-card' data-job='{E(rec.get('state'))}' style='{style}'><b>{E(au.sentence(rec))}</b>{note}{button}{more}</div>"
        if active:
            return out
    if proposals:
        hours = "".join(f"<option value='{h:g}'{' selected' if h == 4 else ''}>{E(_('{h:g} h').format(h=h))}</option>" for h in (1, 2, 4, 8, 12))
        tip = E(_("what the AI writes in its working session is carried out without asking you each time; removals, safety parameters and "
                  "confirmations still wait for you, and the session can be undone"))
        out += (f"<form class='inline' method='post' action='/assistant/authorise' title='{tip}'><span class='as-note'>{E(_('A large job?'))}</span> "
                f"<input name='note' maxlength='300' style='width:22em' placeholder='{E(_('what it is, in a few words'))}'> <select name='hours'>{hours}</select> "
                f"<button class='btn sec'>{E(_('Accept the whole job'))}</button></form>")
    return out


def _sessions(root) -> str:
    out = ""
    for r in asst.ai_sessions(root, 2):
        sid = int(r["id"])
        if r.get("state") == "open":
            txt = _("Session {n} is open — {note} (started {when} by {actor})").format(n=sid, note=r.get("note") or "-", when=_when(r.get("started")), actor=r.get("actor", "?"))
        else:
            txt = _("Session {n} kept — {note} (ended {when})").format(n=sid, note=r.get("note") or "-", when=_when(r.get("ended")))
        out += (f"<p style='margin:3px 0'>{E(txt)} <form class='inline' method='post' action='/assistant/undo/{sid}' data-confirm='undo'>"
                f"<button class='btn sec' title='{E(_('the model files go back as they were when the session started'))}'>{E(_('Undo the session'))}</button></form></p>")
    return out


def _feed(root) -> str:
    rows = asst.activity(root, 12)
    if not rows:
        return ("<p class='as-note'>" + E(_("No AI has worked on this project on this computer yet. Connect your assistant to OpenPnID: what it does "
                                              "appears here while it works.")) + f" <a class='btn sec' href='/connect-ai'>{E(_('Connect your AI'))}</a></p>")
    trs = ""
    groups: list = []                            # 0.15.99: the same line again and again (the same error, Accept pressed eight times) is one line ×N
    for r in rows:
        k = (r.get("actor"), r.get("op"), bool(r.get("ok")), bool(r.get("preview")), r.get("error"), tuple(r.get("objects") or []),
             tuple(r.get("changes") or []), r.get("request"))
        if groups and groups[-1][0] == k:
            groups[-1][2] += 1
        else:
            groups.append([k, r, 1])
    for _k, r, times in groups:
        cls = "as-read" if r.get("kind") == "read" else ("as-err" if not r.get("ok") else "")
        what = ""
        if r.get("error"):
            what = E(r["error"])
        elif r.get("request"):
            what = E((_("proposal {n} waiting") if r.get("proposal") else _("request {n} waiting")).format(n=r["request"]))
        elif r.get("changes"):
            what = E("; ".join(r["changes"][:3])) + (" …" if len(r["changes"]) > 3 else "")
        if r.get("preview"):
            what = E(_("preview: ")) + what
        if times > 1:
            what += f" <b class='as-times'>×{times}</b>"
        objs = " ".join(_obj_link(o) for o in r.get("objects") or [])
        trs += (f"<tr class='{cls}'><td class='k'>{E(_when(r.get('ts')))}</td><td>{E(r.get('actor'))}</td><td class='as-op'><b>{E(r.get('op'))}</b>"
                f"{'' if r.get('ok') else ' ✘'}</td><td>{objs}</td><td>{what}</td></tr>")
    return f"<table class='as-feed'>{trs}</table>"


def fragment(root) -> str:
    """The content of the strip (also GET /assistant/strip, polled by assistant.js while the strip is open)."""
    waiting = ai_rq.pending(root)
    sugg = asst.open_suggestions(root)
    on = asst.proposals_on(root)
    n = len(waiting) + len(sugg)
    badge = f"<span class='as-badge' title='{E(_('waiting for you'))}'>{n}</span>" if n else ""
    sw = (f"<form class='inline as-sw' method='post' action='/assistant/propose' onclick='event.stopPropagation()'>"
          f"<input type='hidden' name='on' value='{'0' if on else '1'}'>"
          f"<label style='display:inline;font-weight:normal;margin:0' title='{E(_('on: what an AI wants to change waits here as a proposal until you accept it'))}'>"
          f"<input type='checkbox' {'checked' if on else ''} onchange='this.form.submit()'> {E(_('The AI proposes, I accept'))}</label></form>")
    head = (f"<div class='as-head' data-as-toggle='1'><b>{E(_('AI assistant'))}</b>{badge}"
            f"<span class='as-note'>{E(_('what an AI does on this project, live'))}</span>{sw}"
            f"<button type='button' class='btn sec' data-as-close='1' style='padding:0 8px' title='{E(_('close the strip (it stays closed in this browser)'))}'>&times;</button></div>")
    ask = ""
    if "propose" not in asst.settings(root) and asst.activity(root, 1):      # 0.16.60 (LISTA 86): a project of before, an AI came
        ask = (f"<div class='banner' style='background:#fff6e0;border-color:#a33e03'>{E(_('An AI works on this project. Should its changes wait here until you accept them?'))} "
               f"<form class='inline' method='post' action='/assistant/propose'><input type='hidden' name='on' value='1'><button class='btn'>{E(_('Yes, I accept them one by one'))}</button></form> "
               f"<form class='inline' method='post' action='/assistant/propose'><input type='hidden' name='on' value='0'><button class='btn sec'>{E(_('No, it changes the project by itself'))}</button></form></div>")
    body = ask + _job(root, on) + _waiting(root) + _suggestions(root) + _sessions(root) + _feed(root)
    return f"{head}<div class='as-body'>{body}</div>"


def strip(root) -> str:
    """The strip at the bottom of a page: hidden until assistant.js decides (open / closed per browser; shown by itself when an AI
    worked here in the last hours or something waits for the user)."""
    try:
        active = asst.recent(root)
        inner = fragment(root)
    except Exception:          # noqa: BLE001 — a page without the strip rather than a page that does not open
        return ""
    from ..ops import authorisation as au
    try:
        job = au.current(root)
    except Exception:          # noqa: BLE001 — as above
        job = None
    pill = ""
    if job:                                      # 0.17.3: seen on every page while it lasts, also with the strip closed
        pill = (f"<form method='post' action='/assistant/withdraw' data-job-pill='1' style='position:fixed;right:12px;bottom:44px;z-index:60;background:#fff6e0;"
                f"border:1px solid #a33e03;border-radius:6px;padding:4px 8px;font-size:12px'>{E(au.sentence(job))} "
                f"<button class='btn sec' style='padding:0 8px'>{E(_('Withdraw'))}</button></form>")
    return (f"{pill}<div id='p15as' class='closed' hidden data-active='{1 if active else 0}'>{inner}</div>"
            f"<script>window.P15AS = {json.dumps(texts(), ensure_ascii=False)};</script><script src='/static/assistant.js'></script>")


def failed_text(n: int, res: dict) -> str:
    """0.15.99: the banner after an Accept or an Approve whose check answered with an error."""
    return _("Proposal or request {n} could not be carried out: {error}. The project changed after it was asked; it is no longer waiting "
             "(Dismiss closes it). Ask the AI again if it is still needed.").format(n=n, error=(res.get("error") or {}).get("message") or "?")


def post(app, user: str, path: str, form: dict, body: bytes | None = None):
    """The forms of the strip. Returns (flash or None) — the caller goes back to the page it came from."""
    from ..ops import core
    root = app.root
    if path == "/assistant/batch":                          # 0.16.36 (point 90bis)
        return batch(root, user, form.get("do") or "", form.get("sel_list") or ([form["sel"]] if form.get("sel") else []))
    m = re.fullmatch(r"/assistant/(accept|reject)/(\d+)", path)
    if m:
        n = int(m[2])
        if m[1] == "reject":
            r = ai_rq.reject(root, n, user)
            if r.get("note"):
                return _("Proposal or request {n} dismissed.").format(n=n), True
            if r.get("kind") == "proposal":
                return _("Proposal {n} rejected: nothing was changed.").format(n=n), True
            return _("Request {n} rejected: nothing was changed.").format(n=n), True
        res = asst.accept(root, n, user or "user", seen=form.get("seen") or "")
        if res.get("refreshed"):
            return _("Proposal {n}: the project changed since it was proposed and it would now do something else. Its new changes are in the "
                     "strip: check them and accept again.").format(n=n), False
        if res.get("ok"):
            return "\n".join([_("Proposal {n} carried out.").format(n=n)] + list(res.get("changes", [])) + list(res.get("warnings", []))), True
        if res.get("failed"):
            return failed_text(n, res), False
        return res["error"]["message"], False
    m = re.fullmatch(r"/assistant/suggestion/(\d+)/(close|accept)", path)
    if m:
        n = int(m[1])
        s = next((x for x in asst.open_suggestions(root) if int(x["id"]) == n), None)
        if m[2] == "close" or s is None or not s.get("request"):
            asst.close_suggestion(root, n, "closed", user)
            return None
        res = asst.accept(root, int(s["request"]), user or "user")
        if res.get("refreshed"):
            return _("Proposal {n}: the project changed since it was proposed and it would now do something else. Its new changes are in the "
                     "strip: check them and accept again.").format(n=s["request"]), False
        if res.get("ok"):
            asst.close_suggestion(root, n, "accepted", user)
            return "\n".join([_("Proposal {n} carried out.").format(n=s["request"])] + list(res.get("changes", []))), True
        if res.get("failed"):
            asst.close_suggestion(root, n, "closed", user)
            return failed_text(int(s["request"]), res), False
        return res["error"]["message"], False
    m = re.fullmatch(r"/assistant/undo/(\d+)", path)
    if m:
        res = core.run(root, "session_undo", {"session": int(m[1])}, actor=user or "user")
        if res.get("ok"):
            return "\n".join([_("Session {n} undone.").format(n=m[1])] + list(res.get("changes", [])) + list(res.get("warnings", []))), True
        return res["error"]["message"], False
    if path == "/assistant/authorise":                       # 0.17.3
        from ..ops import authorisation as au
        rec = au.grant(root, user or "user", form.get("hours") or 4, form.get("note") or "")
        return au.sentence(rec) + ". " + _("Removals, safety parameters and confirmations still wait for you."), True
    if path == "/assistant/withdraw":
        from ..ops import authorisation as au
        rec = au.close(root, "withdrawn", user or "user")
        return (au.sentence(rec) if rec else _("No job is authorised.")), True
    if path == "/assistant/propose":
        on = form.get("on") == "1"
        asst.set_proposals(root, on, user)
        return (_("The AI proposes, I accept: on — what an AI wants to change waits in the strip until you accept it.") if on
                else _("The AI proposes, I accept: off — an AI changes the project by itself again (it still never deletes without you).")), True
    raise ValueError(_("not found"))
