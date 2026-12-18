/* 0.15.81 (point 66 of the list; 13:29: "non fare
   rigenerazione automatica ogni 3 secondi") — the page of a drawing in its own browser tab:
   - Refresh: reloads the page keeping the zoom and the scroll of every picture (sessionStorage of the tab);
   - back on the tab (visibilitychange): ONE light request of the dates of the files; if the drawing changed, a note with Refresh —
     the page never reloads by itself, and nothing runs while the tab is open (no timer);
   - Find: the ids of the cells and the texts of the pictures (tags, names, line numbers), read from the SVG files when you search;
     every hit framed in orange, the first one brought into view, ↑ ↓ for the others; "open" goes to the object in the tab of the
     dashboard; nothing found says whether the tag is not drawn (yet) or not a tag of the project. */
(function () {
  var root = document.getElementById('drawingtab');
  if (!root) return;
  var KEY = 'openpnid-zoom:' + location.pathname;
  var T = {};
  try { T = JSON.parse(root.getAttribute('data-texts') || '{}'); } catch (e) { T = {}; }

  function boxes() { return Array.prototype.slice.call(document.querySelectorAll('.zoombox')); }
  function zoomOf(box) {
    var img = box.querySelector('img');
    if (!img || !img.naturalWidth) return 1;
    var w = parseFloat(img.style.width || '0');
    return w ? w / img.naturalWidth : img.getBoundingClientRect().width / img.naturalWidth;
  }

  // ---------------------------------------------------------------- Refresh keeping zoom and scroll
  function save() {
    var st = {};
    boxes().forEach(function (b) { st[b.id] = [zoomOf(b), b.scrollLeft, b.scrollTop]; });
    st._y = window.scrollY;
    try { sessionStorage.setItem(KEY, JSON.stringify(st)); } catch (e) { /* private mode: reload without the zoom */ }
  }
  function restore() {
    var st = null;
    try { st = JSON.parse(sessionStorage.getItem(KEY) || 'null'); sessionStorage.removeItem(KEY); } catch (e) { st = null; }
    if (!st) return;
    boxes().forEach(function (b) {
      var v = st[b.id], img = b.querySelector('img');
      if (!v || !img) return;
      var apply = function () {
        if (window['zoom_' + b.id]) window['zoom_' + b.id](v[0]);
        b.scrollLeft = v[1]; b.scrollTop = v[2];
      };
      if (img.complete && img.naturalWidth) apply(); else img.addEventListener('load', apply);
    });
    if (st._y) window.scrollTo(0, st._y);
  }
  window.drawingRefresh = function () { save(); location.reload(); };
  restore();

  // ---------------------------------------------------------------- back on the tab: has the drawing changed?
  var stampUrl = (document.getElementById('dt-stamp') || {}).href, stamp = root.getAttribute('data-stamp');
  var note = document.getElementById('dt-changed');
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState !== 'visible' || !stampUrl || !note) return;
    fetch(stampUrl, { cache: 'no-store', credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.stamp && d.stamp !== stamp) {
        note.querySelector('.dt-when').textContent = d.when || '';
        note.style.display = '';
      }
    }).catch(function () { /* the server is not there: nothing to say */ });
  });

  // ---------------------------------------------------------------- Find
  /* 0.15.109: draw.io writes the labels in HTML (html=1 — every tag of our P&ID) inside <switch><foreignObject><div>…, often with
     no <text> to fall back on: Find looks in three places — the id of the cell (data-cell-id: o:<tag>, o:<tag>:N1 — the identity,
     also for a bubble whose tag is on two lines), the text of the foreignObject labels (<br> = a space) and the <text> elements.
     Compared without upper/lower case and without spaces. One result per object: its symbol, its tag and its name (tg:, nm:) are
     one hit, framed together; a nozzle (o:<tag>:N1) is a hit of its own only when the search names it, not the object's tag.
     The picture is measured once: put out of sight in the page, the boxes read from the layout, then taken away. */
  var hits = [], cur = -1, cache = {};
  var input = document.getElementById('dt-find'), out = document.getElementById('dt-found');
  var knownUrl = (document.getElementById('dt-known') || {}).href, gotoUrl = (document.getElementById('dt-goto') || {}).href;
  function norm(s) { return String(s || '').toLowerCase().replace(/\s+/g, ''); }
  function textOf(el) {               // the text of a label, a <br> or a block = a space
    var s = '';
    Array.prototype.forEach.call(el.childNodes, function (n) {
      if (n.nodeType === 3) s += n.data;
      else if (n.nodeType === 1) {
        var t = n.localName;
        if (t === 'br') s += ' ';
        else if (t === 'div' || t === 'p' || t === 'li') s += ' ' + textOf(n) + ' ';
        else s += textOf(n);
      }
    });
    return s;
  }
  function clean(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }
  function owner(id) {                // the object a text cell belongs to: tg:/nm:/nd:<x> → o:<x>
    var m = /^(tg|nm|nd):(.+)$/.exec(id);
    return m ? 'o:' + m[2] : id;
  }
  function safe(svg) {                // the picture comes from draw.io; nothing in it runs in the page
    Array.prototype.forEach.call(svg.querySelectorAll('script,iframe,object,embed'), function (e) { e.parentNode.removeChild(e); });
    Array.prototype.forEach.call(svg.querySelectorAll('*'), function (e) {
      Array.prototype.slice.call(e.attributes).forEach(function (a) { if (/^on/i.test(a.name)) e.removeAttribute(a.name); });
    });
  }
  function measure(svg, img) {        // [{id, own, texts, box:[x, y, w, h] in pixels of the picture at zoom 1}]
    var holder = document.createElement('div');
    holder.style.cssText = 'position:absolute;left:-100000px;top:0;visibility:hidden;pointer-events:none';
    if (img.naturalWidth) { svg.setAttribute('width', img.naturalWidth); svg.setAttribute('height', img.naturalHeight); }
    holder.appendChild(svg);
    document.body.appendChild(holder);
    var o = svg.getBoundingClientRect(), items = [];
    function rect(el) {
      var r = el.getBoundingClientRect();
      return (r.width || r.height) ? [r.left - o.left, r.top - o.top, r.right - o.left, r.bottom - o.top] : null;
    }
    function union(a, b) { return !a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])]; }
    function mine(g, el) { var c = el.parentNode && el.parentNode.closest ? el.parentNode.closest('[data-cell-id]') : null; return c === g; }
    function look(g, id) {            // the texts and the box of a cell (or, without ids, of one label)
      var texts = [], box = null;
      var fos = g.localName === 'foreignObject' ? [g] : Array.prototype.filter.call(g.getElementsByTagName('foreignObject'), function (fo) { return !id || mine(g, fo); });
      fos.forEach(function (fo) {
        var t = clean(textOf(fo));
        if (t) texts.push(t);
        Array.prototype.forEach.call(fo.querySelectorAll('div,span'), function (d) {   // the label itself, not the 100% box of the foreignObject
          if (!d.querySelector('div') && clean(d.textContent)) box = union(box, rect(d));
        });
      });
      var tx = g.localName === 'text' ? [g] : Array.prototype.filter.call(g.getElementsByTagName('text'), function (t) { return !id || mine(g, t); });
      tx.forEach(function (t) { var s = clean(t.textContent); if (s) { texts.push(s); box = union(box, rect(t)); } });
      if (id) {
        Array.prototype.forEach.call(g.querySelectorAll('path,rect,ellipse,circle,line,polyline,polygon,image,use'), function (el) {
          if (mine(g, el) && !(el.closest && el.closest('foreignObject'))) box = union(box, rect(el));
        });
      }
      return { texts: texts, box: box };
    }
    var groups = svg.querySelectorAll('g[data-cell-id]');
    Array.prototype.forEach.call(groups, function (g) {
      var id = g.getAttribute('data-cell-id');
      if (!id || id === '0' || id === '1') return;
      var r = look(g, id);
      if (!r.box && !r.texts.length) return;
      items.push({ id: id, own: owner(id), texts: r.texts, box: r.box });
    });
    // labels outside any cell (a picture exported by an older draw.io, without ids)
    Array.prototype.forEach.call(svg.querySelectorAll('foreignObject,text'), function (el) {
      if (el.closest('[data-cell-id]') && groups.length) return;
      var sw = el.localName === 'text' ? el.closest('switch') : null;
      if (sw && sw.querySelector('foreignObject')) return;                // the fallback of a label already read
      var r = look(el, null);
      if (r.texts.length && r.box) items.push({ id: '', own: '', texts: r.texts, box: r.box });
    });
    document.body.removeChild(holder);
    return items;
  }
  function svgOf(box) {
    var img = box.querySelector('img');
    if (!img) return Promise.resolve(null);
    if (cache[img.src]) return Promise.resolve(cache[img.src]);
    return fetch(img.src, { credentials: 'same-origin' }).then(function (r) { return r.text(); }).then(function (t) {
      var doc = new DOMParser().parseFromString(t, 'image/svg+xml'), svg = doc.documentElement;
      if (!svg || svg.localName !== 'svg') return null;
      svg = document.importNode(svg, true);
      safe(svg);
      cache[img.src] = { items: measure(svg, img) };
      return cache[img.src];
    }).catch(function () { return null; });
  }
  function clear() {
    document.querySelectorAll('.dt-hit').forEach(function (h) { h.parentNode.removeChild(h); });
  }
  function place() {
    hits.forEach(function (h, k) {
      var z = zoomOf(h.box), b = h.rect;
      h.el.style.left = (b[0] * z - 4) + 'px';
      h.el.style.top = (b[1] * z - 4) + 'px';
      h.el.style.width = ((b[2] - b[0]) * z + 8) + 'px';
      h.el.style.height = ((b[3] - b[1]) * z + 8) + 'px';
      h.el.className = 'dt-hit' + (k === cur ? ' dt-cur' : '');
    });
  }
  function tagOf(h) {                 // the tag to open in the dashboard: from the id of the cell, else from the text
    var m = /^o:([^:]+)/.exec(h.own || '');
    if (m) return m[1];
    m = /\d{5}[A-Z]+\d+/.exec((h.text || '').replace(/\s+/g, ''));
    return m ? m[0] : '';
  }
  function show(k) {
    if (!hits.length) return;
    cur = (k + hits.length) % hits.length;
    place();
    var h = hits[cur];
    h.box.scrollIntoView({ block: 'nearest' });
    h.box.scrollLeft = Math.max(0, parseFloat(h.el.style.left) - h.box.clientWidth / 2);
    h.box.scrollTop = Math.max(0, parseFloat(h.el.style.top) - h.box.clientHeight / 2);
    var sheet = h.box.getAttribute('data-sheet') || '';
    out.innerHTML = '';
    out.appendChild(document.createTextNode((T.of || '{k} of {n}').replace('{k}', cur + 1).replace('{n}', hits.length) + (sheet ? ' · ' + sheet : '') + ' · ' + h.text + ' '));
    var tag = tagOf(h);
    if (tag && gotoUrl) {
      var a = document.createElement('a');
      a.href = gotoUrl + '?o=' + encodeURIComponent(tag);
      a.target = root.getAttribute('data-dashboard') || '_blank';
      a.textContent = T.open || 'open';
      out.appendChild(a);
    }
  }
  function nothing(q) {               // not in the pictures: a tag of the project not drawn (yet), or no such tag
    out.textContent = T.none || 'not found';
    if (!knownUrl) return;
    fetch(knownUrl + '?q=' + encodeURIComponent(q), { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) {
      if (norm(input.value) !== q) return;
      if (d && d.tags && d.tags.length) out.textContent = (T.undrawn || '{tag}: not drawn').replace('{tag}', d.tags.join(', ') + (d.more ? ' …' : ''));
      else out.textContent = T.notag || T.none || 'not found';
    }).catch(function () { /* the server is not there: "not found" stays */ });
  }
  function find() {
    var q = norm(input.value);
    clear(); hits = []; cur = -1;
    if (!q) { out.textContent = ''; return; }
    out.textContent = T.searching || '…';
    var bs = boxes();
    Promise.all(bs.map(svgOf)).then(function (svgs) {
      svgs.forEach(function (svg, i) {
        if (!svg) return;
        var byOwner = {}, order = [];
        svg.items.forEach(function (it) {
          var inId = it.id && norm(it.id).indexOf(q) >= 0;
          var inText = it.texts.some(function (t) { return norm(t).indexOf(q) >= 0; });
          if (!inId && !inText) return;
          var nz = /^o:([^:]+):(.+)$/.exec(it.own || '');
          if (nz && norm(nz[1]).indexOf(q) >= 0) return;          // the search names the object, not this nozzle of it
          var key = it.own || ('#' + order.length);
          if (!byOwner[key]) { byOwner[key] = { own: it.own, rect: null, label: '' }; order.push(key); }
          var hit = byOwner[key];
          hit.rect = !hit.rect ? it.box : !it.box ? hit.rect : [Math.min(hit.rect[0], it.box[0]), Math.min(hit.rect[1], it.box[1]), Math.max(hit.rect[2], it.box[2]), Math.max(hit.rect[3], it.box[3])];
          hit.label = hit.label || it.texts.filter(function (t) { return norm(t).indexOf(q) >= 0; })[0] || '';
        });
        order.forEach(function (key) {
          var hit = byOwner[key];
          var name = /^o:/.test(hit.own || '') ? hit.own.slice(2) : '';     // the tag (tag:N1 for a nozzle)
          hit.text = !name ? hit.label : (hit.label && norm(hit.label) !== norm(name) ? name + ' (' + hit.label + ')' : name);
          if (!hit.rect) {                                           // a cell found by its id, with no box of its own: the box of its object
            svg.items.forEach(function (it) { if (it.own === hit.own && it.box) hit.rect = it.box; });
          }
          if (!hit.rect) return;
          var el = document.createElement('div');
          bs[i].appendChild(el);
          hits.push({ box: bs[i], rect: hit.rect, own: hit.own, text: hit.text, el: el });
        });
      });
      if (!hits.length) { nothing(q); return; }
      show(0);
    });
  }
  if (input) {
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); if (hits.length && norm(input.value) === input.getAttribute('data-q')) show(cur + 1); else { input.setAttribute('data-q', norm(input.value)); find(); } }
    });
    var up = document.getElementById('dt-prev'), dn = document.getElementById('dt-next');
    if (up) up.addEventListener('click', function () { show(cur - 1); });
    if (dn) dn.addEventListener('click', function () { if (!hits.length) { input.setAttribute('data-q', norm(input.value)); find(); } else show(cur + 1); });
  }
  if (window.ResizeObserver) {          // the frames follow the zoom (an event, not a timer)
    var ro = new ResizeObserver(function () { if (hits.length) place(); });
    boxes().forEach(function (b) { var img = b.querySelector('img'); if (img) ro.observe(img); });
  }
})();
