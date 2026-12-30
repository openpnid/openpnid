/* OpenPnID 0.15.92 (point 70, B) — the assistant strip at the bottom of every page (webui/assistant_strip.py).
 *
 * - Open or closed is remembered per browser (localStorage, in try/catch: a browser that refuses it just starts closed). With nothing
 *   remembered, the strip shows itself only when an AI worked on the project in the last hours or something waits for the user
 *   (data-active); the link "AI" in the header opens and closes it.
 * - While it is open its content is asked again every few seconds (GET /assistant/strip) and replaced when it changed; closed, nothing
 *   is asked.
 * - What the user has in front of them is sent to the server (POST /assistant/screen): the page, its title and heading, the fields
 *   changed and not saved (static/dirty.js) — when the page opens and a moment after a field changes. It stays on this computer.
 * - The forms of the strip that undo or reject ask first (data-confirm).
 * - 0.16.36 (point 90bis): the boxes of the waiting proposals (strip and page Requests): Select all, the count, Discard selected asks once,
 *   nothing ticked = nothing sent; the boxes ticked stay ticked when the strip is asked again.
 */
(function () {
  "use strict";
  var T = window.P15AS || {};
  var KEY = "p15as";
  var POLL = 4000;
  var box = null, timer = null, last = "", sendTimer = null;

  function pref() { try { return window.localStorage.getItem(KEY) || ""; } catch (e) { return ""; } }
  function setPref(v) { try { window.localStorage.setItem(KEY, v); } catch (e) { /* not kept: fine */ } }

  function base() {
    var m = /^\/p\/[^/]+/.exec(location.pathname);
    return m ? m[0] : "";
  }

  function show(open) {
    if (!box) return;
    box.hidden = false;
    if (open) box.classList.remove("closed"); else box.classList.add("closed");
    if (open) startPoll(); else stopPoll();
  }

  function hide() { if (box) { box.hidden = true; stopPoll(); } }

  function apply() {
    var p = pref(), active = box.getAttribute("data-active") === "1";
    if (p === "open") show(true);
    else if (p === "closed") { if (active) show(false); else hide(); }
    else if (active) show(true);
    else hide();
  }

  function toggle() {
    if (!box) return;
    var open = !box.hidden && !box.classList.contains("closed");
    setPref(open ? "closed" : "open");
    show(!open);
  }

  function refresh() {
    var x = new XMLHttpRequest();
    x.open("GET", base() + "/assistant/strip", true);
    x.onload = function () {
      if (x.status !== 200 || !box) return;
      var html = x.responseText;
      if (html !== last) {
        last = html;
        var open = !box.classList.contains("closed");
        var ticked = {}, old = box.querySelectorAll("input[data-batch-sel]:checked");
        for (var i = 0; i < old.length; i++) ticked[old[i].value] = true;
        box.innerHTML = html;
        var now = box.querySelectorAll("input[data-batch-sel]");
        for (var j = 0; j < now.length; j++) if (ticked[now[j].value]) now[j].checked = true;
        count("as-batch");
        if (!open) box.classList.add("closed");
      }
    };
    x.send();
  }

  function boxes(form) { return document.querySelectorAll("input[data-batch-sel='" + form + "']"); }

  function count(form) {
    var all = boxes(form), n = 0;
    for (var i = 0; i < all.length; i++) if (all[i].checked) n++;
    var c = document.querySelector("[data-batch-count='" + form + "']");
    if (c) c.textContent = c.textContent.replace(/^\d+/, String(n));
    var head = document.querySelector("input[data-batch-all='" + form + "']");
    if (head) head.checked = all.length > 0 && n === all.length;
    return n;
  }

  function batchEvents() {
    document.addEventListener("change", function (ev) {
      var t = ev.target;
      if (!t || !t.getAttribute) return;
      var all = t.getAttribute("data-batch-all"), one = t.getAttribute("data-batch-sel");
      if (all) { var b = boxes(all); for (var i = 0; i < b.length; i++) b[i].checked = t.checked; count(all); }
      else if (one) count(one);
    }, true);
    document.addEventListener("submit", function (ev) {
      var f = ev.target, form = f && f.getAttribute && f.getAttribute("data-batch");
      if (!form) return;
      var n = count(form), s = ev.submitter;
      if (!n) { window.alert(T.none_selected || "Tick at least one first."); ev.preventDefault(); ev.stopPropagation(); return; }
      if (s && s.value === "discard" && !window.confirm((T.confirm_discard || "Reject the {n} selected?").replace("{n}", n))) { ev.preventDefault(); ev.stopPropagation(); }
    }, true);
  }

  function startPoll() { if (!timer) timer = setInterval(refresh, POLL); }
  function stopPoll() { if (timer) { clearInterval(timer); timer = null; } }

  function screenData() {
    var h = document.querySelector("main h1");
    var d = { path: location.pathname.replace(/^\/p\/[^/]+/, "") + location.search, title: document.title, heading: h ? h.textContent : "", changed: [] };
    try { if (window.OpenPnIDDirty && window.OpenPnIDDirty.changes) d.changed = window.OpenPnIDDirty.changes(); } catch (e) { /* none */ }
    return d;
  }

  function sendScreen() {
    try {
      var x = new XMLHttpRequest();
      x.open("POST", base() + "/assistant/screen", true);
      x.setRequestHeader("Content-Type", "application/json");
      x.send(JSON.stringify(screenData()));
    } catch (e) { /* the strip is a help, never in the way */ }
  }

  function later() { if (sendTimer) clearTimeout(sendTimer); sendTimer = setTimeout(sendScreen, 1500); }

  function init() {
    batchEvents();                                     // the page Requests has the same boxes, with or without the strip
    box = document.getElementById("p15as");
    if (!box) return;
    last = box.innerHTML;
    apply();
    box.addEventListener("click", function (ev) {
      var t = ev.target;
      if (t.closest && t.closest("[data-as-close]")) { ev.preventDefault(); setPref("closed"); show(false); return; }
      if (t.closest && t.closest("form, a, button, input, label")) return;
      if (t.closest && t.closest("[data-as-toggle]")) toggle();
    });
    box.addEventListener("submit", function (ev) {
      var f = ev.target, c = f.getAttribute && f.getAttribute("data-confirm");
      if (c && !window.confirm(c === "undo" ? (T.confirm_undo || "Undo?") : (T.confirm_reject || "Reject?"))) { ev.preventDefault(); ev.stopPropagation(); }
    }, true);
    var links = document.querySelectorAll("[data-as-link]");
    for (var i = 0; i < links.length; i++) links[i].addEventListener("click", function (ev) { ev.preventDefault(); toggle(); });
    document.addEventListener("input", later, true);
    document.addEventListener("change", later, true);
    sendScreen();
  }

  window.OpenPnIDAssistant = { toggle: toggle, refresh: refresh, screen: screenData };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
