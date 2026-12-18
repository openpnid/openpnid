/* OpenPnID 0.15.88 (point 29 of the list) — unsaved changes, in every form that has a Save button.
 *
 * A form "has a Save" when one of its buttons says Save (window.P15D.save, translated: Save, Save and Load, Save the rule…) and it
 * has a field the user can change. While its fields differ from what the page brought:
 *   - a bar at the top of the page: "Unsaved changes (n fields) — Save / Discard". Save presses the Save button of the form itself
 *     (same name and value, so _version and the optimistic lock stay as they are); Discard loads the page again;
 *   - the changed fields have an orange border;
 *   - leaving the page asks first: closing, reloading, going back (beforeunload), a link of the dashboard, a button that sends
 *     another form of the same page (that form would lose the fields of this one). Pressing a button of the form itself does not ask.
 * Parts that save by themselves (no Save button) do not count. A form can opt out with data-nodirty.
 */
(function () {
  "use strict";
  var T = window.P15D || {};
  var SAVE = String(T.save || "Save").toLowerCase();
  var tracked = [];          // {form, start: {key: value}, save: button}
  var leaving = false;       // a form of ours is being sent: no question

  function saveButton(form) {
    var bs = form.querySelectorAll("button, input[type=submit]");
    for (var i = 0; i < bs.length; i++) {
      var b = bs[i];
      if ((b.type || "submit") !== "submit") continue;
      var t = String(b.textContent || b.value || "").trim().toLowerCase();
      if (t === SAVE || t.indexOf(SAVE + " ") === 0) return b;
    }
    return null;
  }

  function editable(form) {
    return form.querySelector("input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea") !== null;
  }

  function fields(form) {
    var out = {};
    var els = form.elements;
    for (var i = 0; i < els.length; i++) {
      var e = els[i];
      if (!e.name || e.disabled || e.name === "_version") continue;
      var tp = (e.type || "").toLowerCase();
      if (tp === "submit" || tp === "button" || tp === "reset" || tp === "file") continue;
      var key = e.name + "#" + i;
      if (tp === "checkbox" || tp === "radio") out[key] = e.checked ? "1" : "";
      else if (e.multiple && e.options) {
        var v = [];
        for (var j = 0; j < e.options.length; j++) if (e.options[j].selected) v.push(e.options[j].value);
        out[key] = v.join("\u0001");
      } else out[key] = String(e.value);
    }
    return out;
  }

  function changed(t) {
    var now = fields(t.form), n = 0, keys = {};
    var k;
    for (k in now) { keys[k] = 1; if (t.start[k] !== now[k]) n++; }
    for (k in t.start) if (!keys[k]) n++;
    return n;
  }

  function mark(t) {
    var els = t.form.elements;
    for (var i = 0; i < els.length; i++) {
      var e = els[i];
      if (!e.name || e.name === "_version") continue;
      var tp = (e.type || "").toLowerCase();
      if (tp === "submit" || tp === "button" || tp === "hidden") continue;
      var key = e.name + "#" + i;
      var v = (tp === "checkbox" || tp === "radio") ? (e.checked ? "1" : "") : String(e.value);
      if (e.multiple && e.options) continue;
      if (t.start[key] !== undefined && t.start[key] !== v) e.classList.add("p15dirty");
      else if (t.start[key] === undefined && v !== "") e.classList.add("p15dirty");
      else e.classList.remove("p15dirty");
    }
  }

  var bar = null;
  function showBar(t, n) {
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "p15dirtybar";
      bar.setAttribute("role", "status");
      var main = document.querySelector("main") || document.body;
      main.insertBefore(bar, main.firstChild);
    }
    bar.innerHTML = "";
    var b = document.createElement("b");
    b.textContent = T.unsaved || "Unsaved changes";
    var s = document.createElement("span");
    s.textContent = " (" + String(T.fields || "{n} field(s)").replace("{n}", n) + ") — ";
    var save = document.createElement("button");
    save.type = "button"; save.className = "btn"; save.textContent = T.save || "Save";
    save.onclick = function () { leaving = true; if (t.form.requestSubmit) t.form.requestSubmit(t.save); else t.save.click(); };
    var discard = document.createElement("button");
    discard.type = "button"; discard.className = "btn sec"; discard.textContent = T.discard || "Discard";
    discard.onclick = function () { leaving = true; location.reload(); };
    bar.appendChild(b); bar.appendChild(s); bar.appendChild(save); bar.appendChild(document.createTextNode(" ")); bar.appendChild(discard);
    bar.style.display = "";
  }

  function refresh() {
    var first = null, n = 0;
    for (var i = 0; i < tracked.length; i++) {
      var c = changed(tracked[i]);
      mark(tracked[i]);
      if (c && !first) { first = tracked[i]; n = c; }
    }
    if (first) showBar(first, n);
    else if (bar) bar.style.display = "none";
    return !!first;
  }

  function dirty() {
    for (var i = 0; i < tracked.length; i++) if (changed(tracked[i])) return tracked[i];
    return null;
  }

  function init() {
    var forms = document.querySelectorAll("form");
    for (var i = 0; i < forms.length; i++) {
      var f = forms[i];
      if ((f.getAttribute("method") || "").toLowerCase() !== "post" || f.hasAttribute("data-nodirty")) continue;
      var sb = saveButton(f);
      if (!sb || !editable(f)) continue;
      f.setAttribute("data-dirty", "1");
      tracked.push({ form: f, start: fields(f), save: sb });
    }
    if (!tracked.length) return;
    var later = function () { setTimeout(refresh, 0); };
    document.addEventListener("input", later, true);
    document.addEventListener("change", later, true);
    document.addEventListener("click", function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
      if (a && !ev.defaultPrevented) {
        var href = a.getAttribute("href") || "";
        if (href.charAt(0) === "#" || a.target === "_blank" || /^javascript:/i.test(href) || a.hasAttribute("download")) return;
        if (dirty() && !confirm(T.leave || "Unsaved changes: leave without saving?")) { ev.preventDefault(); ev.stopPropagation(); return; }
        if (dirty()) leaving = true;
        return;
      }
      later();               // a button that adds or removes a row of a table
    }, true);
    document.addEventListener("submit", function (ev) {
      var d = dirty();
      if (d && ev.target !== d.form && !confirm(T.leave || "Unsaved changes: leave without saving?")) { ev.preventDefault(); ev.stopPropagation(); return; }
      leaving = true;
    }, true);
    window.addEventListener("beforeunload", function (ev) {
      if (leaving || !dirty()) return undefined;
      ev.preventDefault();
      ev.returnValue = "";
      return "";
    });
    window.addEventListener("pageshow", function (ev) { if (ev.persisted) { leaving = false; refresh(); } });
  }

  // 0.15.92 (point 70): the fields changed and not saved, for the assistant strip (static/assistant.js → operation screen)
  function labelOf(e) {
    try {
      if (e.id) { var l = document.querySelector("label[for='" + e.id + "']"); if (l) return l.textContent.trim(); }
      var p = e.previousElementSibling;
      if (p && p.tagName === "LABEL") return p.textContent.trim();
      var row = e.closest ? e.closest("tr") : null;
      if (row && row.cells && row.cells.length) return String(row.cells[0].textContent || "").trim();
    } catch (err) { /* no label */ }
    return "";
  }
  function changes() {
    var out = [];
    for (var i = 0; i < tracked.length; i++) {
      var t = tracked[i], now = fields(t.form), els = t.form.elements;
      for (var j = 0; j < els.length; j++) {
        var e = els[j], key = e.name + "#" + j;
        if (!e.name || now[key] === undefined || t.start[key] === now[key]) continue;
        out.push({ name: e.name, label: labelOf(e).slice(0, 80), from: String(t.start[key] === undefined ? "" : t.start[key]).slice(0, 200), to: String(now[key]).slice(0, 200) });
        if (out.length >= 40) return out;
      }
    }
    return out;
  }

  window.OpenPnIDDirty = { refresh: refresh, dirty: function () { return !!dirty(); }, changes: changes };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
