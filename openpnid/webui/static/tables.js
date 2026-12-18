/* OpenPnID dashboard — data tables: resizable columns, multi-column sort, per-column filters, memory, CSV.
 * Plain JavaScript, no library. Applies to every <table> with a <thead> inside <main> (class 'nodt' opts out).
 * Texts come from window.P15T (filled by the server through _()).
 *
 * Filters: a row of inputs under the headers, combined (AND) with the global filter box of the table.
 *   text        contains (case-insensitive)      !text      does not contain
 *   =text       equals                           >5 >=5 <5 <=5   numeric comparison
 *   10..20      numeric range (inclusive)        empty      no filter
 * Sort: click a header (ascending → descending → none); Shift+click adds a secondary column. Numeric columns
 * sort as numbers; empty cells last. Rows with a colspan cell are group headers: rows are sorted inside their
 * group and a group without visible rows is hidden.
 * Memory: widths, sort, filters per table in localStorage (key: page path + table id); 'reset' clears them.
 * CSV: the visible rows (filtered, sorted), values of inputs/selects for editable tables; ';' separated, UTF-8 BOM.
 */
(function () {
  var T = window.P15T || {};
  var t = function (k, d) { return T[k] || d; };

  function cellText(td) {
    var inp = td.querySelector('input:not([type=hidden]),select,textarea');
    if (inp) return inp.tagName === 'SELECT' ? (inp.options[inp.selectedIndex] || {}).text || '' : inp.value;
    return td.textContent.replace(/\s+/g, ' ').trim();
  }
  function num(s) {
    if (s === '' || s == null) return null;
    var m = /^[-+]?\d+([.,]\d+)?(e[-+]?\d+)?$/i.exec(s.trim());
    return m ? parseFloat(s.replace(',', '.')) : null;
  }
  function isGroup(tr) {
    var c = tr.cells[0];
    return !!(c && c.colSpan > 1);
  }
  function store(key, val) { try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { } }
  function load(key) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; } }

  function matches(txt, f) {
    if (!f) return true;
    var v = txt.toLowerCase(), n = num(txt), m;
    if ((m = /^(>=|<=|>|<)\s*(-?[\d.,]+)$/.exec(f))) {
      if (n === null) return false;
      var x = parseFloat(m[2].replace(',', '.'));
      return m[1] === '>' ? n > x : m[1] === '>=' ? n >= x : m[1] === '<' ? n < x : n <= x;
    }
    if ((m = /^(-?[\d.,]+)\s*\.\.\s*(-?[\d.,]+)$/.exec(f))) {
      if (n === null) return false;
      return n >= parseFloat(m[1].replace(',', '.')) && n <= parseFloat(m[2].replace(',', '.'));
    }
    if (f[0] === '=') return v === f.slice(1).trim().toLowerCase();
    if (f[0] === '!') return v.indexOf(f.slice(1).trim().toLowerCase()) < 0;
    return v.indexOf(f.toLowerCase()) >= 0;
  }

  function enhance(table, idx) {
    if (!table.tHead || !table.tHead.rows.length || table.classList.contains('nodt')) return;
    var head = table.tHead.rows[0], ths = Array.prototype.slice.call(head.cells);
    var ncol = ths.length, tbody = table.tBodies[0];
    if (!tbody) return;
    var key = 'p15dt:' + location.pathname + ':' + (table.id || idx);
    var state = load(key) || { w: {}, sort: [], f: {}, g: '' };
    var keepFilters = !table.hasAttribute('data-nofilter');      // 0.15.10: the candidates of Connect / Mount start unfiltered
    if (!keepFilters) { state.f = {}; state.g = ''; }
    var allRows = Array.prototype.slice.call(tbody.rows);
    var original = allRows.slice();

    // ---------------------------------------------------------------- toolbar (global filter, count, reset, csv)
    var bar = document.createElement('div'); bar.className = 'dtbar';
    var global = table.parentNode.parentNode.querySelector("input.filter[data-dt='" + table.id + "']");
    if (!global) {
      global = document.createElement('input'); global.className = 'filter'; global.placeholder = t('filter', 'filter…');
      bar.appendChild(global);
    } else {
      global.parentNode.removeChild(global); bar.appendChild(global);
      var old = document.getElementById(table.id + '-n'); if (old) old.parentNode.removeChild(old);
    }
    var count = document.createElement('span'); count.className = 'k dtn'; bar.appendChild(count);
    var reset = document.createElement('button'); reset.type = 'button'; reset.className = 'btn sec'; reset.textContent = t('reset', 'reset');
    reset.title = t('reset_help', 'clear filters, sort and column widths of this table'); bar.appendChild(reset);
    var csv = document.createElement('button'); csv.type = 'button'; csv.className = 'btn sec'; csv.textContent = t('csv', 'CSV');
    csv.title = t('csv_help', 'download the visible rows (filtered, sorted) as CSV'); bar.appendChild(csv);
    var wrap = table.parentNode; wrap.parentNode.insertBefore(bar, wrap);
    global.value = state.g || '';

    // ---------------------------------------------------------------- filter row
    var frow = document.createElement('tr'); frow.className = 'dtf';
    var finputs = [];
    for (var i = 0; i < ncol; i++) {
      var td = document.createElement('th');
      if (ths[i].textContent.trim() !== '' || i < ncol - 1) {
        var inp = document.createElement('input'); inp.placeholder = '⌕'; inp.title = t('filter_help', 'text = contains · !text = excludes · =text · >5 <=5 · 10..20');
        inp.value = state.f[i] || ''; inp.setAttribute('data-col', i); td.appendChild(inp); finputs[i] = inp;
      }
      frow.appendChild(td);
    }
    table.tHead.appendChild(frow);
    // 0.15.60 (point 57): the filter row stays right under the head when the table scrolls inside its box
    function placeFilters() {
      var hh = table.tHead.rows[0].offsetHeight;
      for (var k = 0; k < frow.cells.length; k++) frow.cells[k].style.top = hh + 'px';
    }
    placeFilters(); window.addEventListener('resize', placeFilters); document.addEventListener('mouseup', placeFilters);

    // ---------------------------------------------------------------- sort
    function colValues(c) { return allRows.filter(function (r) { return !isGroup(r); }).map(function (r) { return r.cells[c] ? cellText(r.cells[c]) : ''; }); }
    var numeric = [];
    for (var c = 0; c < ncol; c++) {
      var vals = colValues(c).filter(function (v) { return v !== ''; });
      numeric[c] = vals.length > 0 && vals.every(function (v) { return num(v) !== null; });
    }
    function cmp(a, b, c, dir) {
      var va = a.cells[c] ? cellText(a.cells[c]) : '', vb = b.cells[c] ? cellText(b.cells[c]) : '';
      if (va === '' && vb === '') return 0;
      if (va === '') return 1;
      if (vb === '') return -1;
      var r;
      if (numeric[c]) r = num(va) - num(vb);
      else r = va.localeCompare(vb, undefined, { numeric: true, sensitivity: 'base' });
      return dir === 'desc' ? -r : r;
    }
    function applySort() {
      ths.forEach(function (th, c) {
        var s = state.sort.filter(function (x) { return x[0] === c; })[0];
        var a = th.querySelector('.dts'); if (!a) { a = document.createElement('span'); a.className = 'dts'; th.appendChild(a); }
        a.textContent = s ? (s[1] === 'asc' ? ' ▲' : ' ▼') + (state.sort.length > 1 ? (state.sort.indexOf(s) + 1) : '') : '';
      });
      var rows = state.sort.length ? [] : original.slice();
      if (state.sort.length) {
        var seg = [], cur = [];
        original.forEach(function (r) { if (isGroup(r)) { seg.push(cur); cur = [r]; } else cur.push(r); });
        seg.push(cur);
        seg.forEach(function (s) {
          var g = s.length && isGroup(s[0]) ? s.shift() : null;
          s.sort(function (a, b) {
            for (var k = 0; k < state.sort.length; k++) { var r = cmp(a, b, state.sort[k][0], state.sort[k][1]); if (r) return r; }
            return original.indexOf(a) - original.indexOf(b);
          });
          if (g) rows.push(g);
          rows = rows.concat(s);
        });
      }
      rows.forEach(function (r) { tbody.appendChild(r); });
      allRows = rows;
    }
    var resizing = false;
    ths.forEach(function (th, c) {
      th.classList.add('dth');
      th.addEventListener('click', function (e) {
        if (resizing || e.target.classList.contains('dtr')) return;
        var cur = state.sort.filter(function (x) { return x[0] === c; })[0];
        if (!e.shiftKey) state.sort = cur ? [cur] : [];
        if (!cur) state.sort.push([c, 'asc']);
        else if (cur[1] === 'asc') cur[1] = 'desc';
        else state.sort = state.sort.filter(function (x) { return x !== cur; });
        applySort(); applyFilter(); save();
      });
    });

    // ---------------------------------------------------------------- filter
    function applyFilter() {
      var g = (global.value || '').trim().toLowerCase(), n = 0, total = 0, groupRow = null, groupShown = false;
      allRows.forEach(function (r) {
        if (isGroup(r)) { if (groupRow) groupRow.style.display = groupShown ? '' : 'none'; groupRow = r; groupShown = false; return; }
        total++;
        var show = true;
        if (g && r.textContent.toLowerCase().indexOf(g) < 0) {
          show = Array.prototype.some.call(r.cells, function (td) { return cellText(td).toLowerCase().indexOf(g) >= 0; });
        }
        for (var c = 0; show && c < ncol; c++) {
          var f = (state.f[c] || '').trim();
          if (f && !matches(r.cells[c] ? cellText(r.cells[c]) : '', f)) show = false;
        }
        r.style.display = show ? '' : 'none';
        if (show) { n++; groupShown = true; }
      });
      if (groupRow) groupRow.style.display = groupShown ? '' : 'none';
      count.textContent = n + ' / ' + total;
    }
    finputs.forEach(function (inp, c) {
      if (!inp) return;
      inp.addEventListener('input', function () { state.f[c] = inp.value; applyFilter(); save(); });
    });
    global.addEventListener('input', function () { state.g = global.value; applyFilter(); save(); });

    // ---------------------------------------------------------------- resize
    ths.forEach(function (th, c) {
      var h = document.createElement('span'); h.className = 'dtr'; th.appendChild(h);
      if (state.w[c]) { th.style.width = state.w[c] + 'px'; th.style.minWidth = state.w[c] + 'px'; }
      h.addEventListener('mousedown', function (e) {
        e.preventDefault(); e.stopPropagation(); resizing = true;
        var x0 = e.clientX, w0 = th.offsetWidth;
        function mv(ev) { var w = Math.max(28, w0 + ev.clientX - x0); th.style.width = w + 'px'; th.style.minWidth = w + 'px'; state.w[c] = w; }
        function up() { window.removeEventListener('mousemove', mv); window.removeEventListener('mouseup', up); save(); setTimeout(function () { resizing = false; }, 50); }
        window.addEventListener('mousemove', mv); window.addEventListener('mouseup', up);
      });
      h.addEventListener('dblclick', function (e) { e.stopPropagation(); th.style.width = ''; th.style.minWidth = ''; delete state.w[c]; save(); });
      h.addEventListener('click', function (e) { e.stopPropagation(); });
    });

    // ---------------------------------------------------------------- memory, reset, csv
    function save() {
      if (keepFilters) { store(key, state); return; }
      store(key, { w: state.w, sort: state.sort, f: {}, g: '' });      // widths and sort only
    }
    reset.addEventListener('click', function () {
      state = { w: {}, sort: [], f: {}, g: '' }; try { localStorage.removeItem(key); } catch (e) { }
      global.value = ''; finputs.forEach(function (i) { if (i) i.value = ''; });
      ths.forEach(function (th) { th.style.width = ''; th.style.minWidth = ''; });
      applySort(); applyFilter();
    });
    csv.addEventListener('click', function () {
      var q = function (s) { return '"' + String(s).replace(/"/g, '""') + '"'; };
      var lines = [ths.map(function (th) { return q(th.textContent.replace(/[▲▼]\s*\d*/g, '').trim()); }).join(';')];
      allRows.forEach(function (r) {
        if (r.style.display === 'none') return;
        if (isGroup(r)) { lines.push(q(r.textContent.trim())); return; }
        lines.push(Array.prototype.map.call(r.cells, function (td) { return q(cellText(td)); }).join(';'));
      });
      var blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
      var a = document.createElement('a'); a.href = URL.createObjectURL(blob);
      a.download = (table.id || 'table') + '.csv'; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    });

    applySort(); applyFilter();
  }

  document.addEventListener('DOMContentLoaded', function () {
    var tables = document.querySelectorAll('main table');
    Array.prototype.forEach.call(tables, function (tb, i) { if (tb.tHead) enhance(tb, i); });
  });
})();
