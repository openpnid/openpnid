/* OpenPnID 0.15.41 — suggestions while typing (point 35 of the list). An input with data-suggest="<id>" gets, as you type, the rows of the JSON script with that id
   ([{v: value, l: name, lvl: R|D|O, d: description, s: [synonyms]}]) whose value, name, description or synonyms contain every word
   typed — 'level' gives level_probe and the level switches, 'lt' gives level_probe. Arrows and Enter, or a click, choose; Esc closes.
   Not a closed menu: what is typed stays; the server refuses a value that is not in the list. */
(function () {
  'use strict';
  var box = null, cur = null, shown = [], sel = -1;
  function low(s) { return String(s || '').toLowerCase(); }
  function esc(s) { return String(s || '').replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
  function rows(id) {
    var el = document.getElementById(id);
    if (!el) { return []; }
    try { return JSON.parse(el.textContent); } catch (e) { return []; }
  }
  function rank(r, q) {
    var syn = (r.s || []).map(low);
    if (low(r.v) === q || syn.indexOf(q) >= 0) { return 0; }
    if (low(r.v).indexOf(q) === 0) { return 1; }
    return 2;
  }
  function close() { if (box) { box.parentNode.removeChild(box); } box = null; sel = -1; }
  function mark() {
    if (!box) { return; }
    Array.prototype.forEach.call(box.children, function (c, i) { c.className = i === sel ? 'sg on' : 'sg'; });
    if (sel >= 0 && box.children[sel]) { box.children[sel].scrollIntoView({block: 'nearest'}); }
  }
  function pick(i) {
    if (!cur || !shown[i]) { return; }
    cur.value = shown[i].v;
    cur.dispatchEvent(new Event('input', {bubbles: true}));
    cur.dispatchEvent(new Event('change', {bubbles: true}));
    close();
  }
  function show(inp) {
    var q = low(inp.value).trim(), words = q.split(/\s+/).filter(Boolean);
    shown = rows(inp.getAttribute('data-suggest')).filter(function (r) {
      var hay = [low(r.v), low(r.v).replace(/_/g, ' '), low(r.l), low(r.d), (r.s || []).map(low).join(' ')].join(' ');
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
    shown.sort(function (a, b) { return rank(a, q) - rank(b, q); });
    close();
    cur = inp;
    if (!shown.length) { return; }
    box = document.createElement('div');
    box.className = 'suggest';
    shown.slice(0, 40).forEach(function (r, i) {
      var d = document.createElement('div');
      d.className = 'sg';
      d.innerHTML = '<b>' + esc(r.v) + '</b> ' + esc(r.l) + (r.lvl ? ' <span class="k">(' + esc(r.lvl) + ')</span>' : '') +
                    (r.d ? '<br><small>' + esc(r.d) + '</small>' : '');
      d.addEventListener('mousedown', function (e) { e.preventDefault(); pick(i); });
      box.appendChild(d);
    });
    var rc = inp.getBoundingClientRect();
    box.style.left = (rc.left + window.scrollX) + 'px';
    box.style.top = (rc.bottom + window.scrollY) + 'px';
    box.style.minWidth = Math.max(rc.width, 280) + 'px';
    document.body.appendChild(box);
  }
  function wanted(t) { return t && t.matches && t.matches('input[data-suggest]'); }
  document.addEventListener('focusin', function (e) { if (wanted(e.target)) { show(e.target); } });
  document.addEventListener('input', function (e) { if (wanted(e.target) && e.isTrusted) { show(e.target); } });
  document.addEventListener('focusout', function (e) { if (e.target === cur) { setTimeout(close, 150); } });
  document.addEventListener('keydown', function (e) {
    if (!box || e.target !== cur) { return; }
    var n = box.children.length;
    if (e.key === 'ArrowDown') { sel = (sel + 1) % n; mark(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { sel = (sel - 1 + n) % n; mark(); e.preventDefault(); }
    else if (e.key === 'Enter' && sel >= 0) { pick(sel); e.preventDefault(); }
    else if (e.key === 'Escape') { close(); }
  });
  window.OpenPnIDSuggest = {show: show, close: close};
})();
