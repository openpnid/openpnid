/* OpenPnID — symbols drawn by the browser: mxGraph 4.2.2 (static/mxgraph, offline) with the stencils of our symbols
 * (/static/symbol-stencils.js, from pid/symbols.json). 0.15.16 drew with the viewer of draw.io; 0.15.18 with mxGraph.
 *
 * - the pictures of the box Symbol: <span class='symdraw' data-style data-w data-h>, drawn at once;
 * - the preview of the item in its form (<aside id='symprev'>): the fields of the form, not saved, go to /symbol-preview,
 *   which answers the drawing of the object alone (the code of Generate); drawn here, again at every change.
 * The SVG is written by mxImageExport on an mxSvgCanvas2D, as draw.io exports (gen/compare_own_engines.py compares the two).
 * window.OpenPnIDDraw.svgOf(xml, maxW, maxH, maxScale[, doc, border]) is also used by gen/drawio_png.py and
 * gen/compare_own_engines.py.
 */
(function () {
  'use strict';

  function ready() {
    return typeof window.mxGraph !== 'undefined' && typeof window.mxCodec !== 'undefined' && typeof window.mxUtils !== 'undefined';
  }

  // our stencils, registered under the name the styles give them: shape=stencil(<compressed>) — the name draw.io reads too
  var registered = false;
  function register() {
    if (registered) {
      return;
    }
    registered = true;
    registerStep();
    var all = window.OPENPNID_STENCILS || {};
    for (var name in all) {
      if (Object.prototype.hasOwnProperty.call(all, name) && !window.mxStencilRegistry.getStencil(name)) {
        window.mxStencilRegistry.addStencil(name, new window.mxStencil(window.mxUtils.parseXml(all[name]).documentElement));
      }
    }
  }

  // the arrow of the sheet connectors and battery limits (shape=step of draw.io, which mxGraph alone does not have): its outline
  // and its perimeter, so that a line stops at the edge of the arrow and does not cross its text (0.17.3)
  function stepOutline(b, style, scale) {
    var size = parseFloat(window.mxUtils.getValue(style, 'size', '0.2'));
    var s = window.mxUtils.getValue(style, 'fixedSize', '0') !== '0' ? Math.min(b.width, size * scale) : b.width * Math.min(1, size);
    var P = window.mxPoint, x = b.x, y = b.y, w = b.width, h = b.height;
    return [new P(x, y), new P(x + w - s, y), new P(x + w, y + h / 2), new P(x + w - s, y + h), new P(x, y + h), new P(x + s, y + h / 2)];
  }

  function registerStep() {
    if (window.mxStyleRegistry.getValue('stepPerimeter')) {
      return;
    }
    function Step() {
      window.mxActor.call(this);
    }
    window.mxUtils.extend(Step, window.mxActor);
    Step.prototype.redrawPath = function (c, x, y, w, h) {
      this.addPoints(c, stepOutline({ x: 0, y: 0, width: w, height: h }, this.style, this.scale || 1), false, 0, true);
      c.end();
    };
    window.mxCellRenderer.registerShape('step', Step);
    window.mxStyleRegistry.putValue('stepPerimeter', function (bounds, vertex, next, orthogonal) {
      var pts = stepOutline(bounds, vertex ? vertex.style : {}, vertex ? vertex.view.scale : 1);
      var from = new window.mxPoint(bounds.getCenterX(), bounds.getCenterY());
      if (orthogonal) {
        if (next.x < bounds.x || next.x > bounds.x + bounds.width) {
          from.y = next.y;
        } else {
          from.x = next.x;
        }
      }
      pts.push(pts[0]);
      return window.mxUtils.getPerimeterPoint(pts, from, next);
    });
  }

  // the named styles and the defaults of draw.io that the drawings of OpenPnID use ("text;…", "ellipse;…")
  function stylesheet(graph) {
    var C = window.mxConstants;
    var ss = graph.getStylesheet();
    var v = ss.getDefaultVertexStyle();
    v[C.STYLE_FILLCOLOR] = '#ffffff';
    v[C.STYLE_STROKECOLOR] = '#000000';
    v[C.STYLE_FONTCOLOR] = '#000000';
    v[C.STYLE_FONTFAMILY] = 'Helvetica';
    v[C.STYLE_FONTSIZE] = 11;
    var text = {};
    text[C.STYLE_FILLCOLOR] = 'none';
    text[C.STYLE_STROKECOLOR] = 'none';
    text[C.STYLE_ALIGN] = 'left';
    text[C.STYLE_VERTICAL_ALIGN] = 'top';
    ss.putCellStyle('text', text);
    var ellipse = {};
    ellipse[C.STYLE_SHAPE] = C.SHAPE_ELLIPSE;
    ellipse[C.STYLE_PERIMETER] = window.mxPerimeter.EllipsePerimeter;
    ss.putCellStyle('ellipse', ellipse);
  }

  // the SVG element of a drawing (mxGraphModel XML), scaled to fit maxW x maxH (never above maxScale), with a border in px
  function svgOf(xml, maxW, maxH, maxScale, doc, border) {
    doc = doc || document;
    register();
    var div = document.createElement('div');
    div.style.cssText = 'position:absolute;left:-10000px;top:0;width:10px;height:10px;overflow:hidden';
    document.body.appendChild(div);
    var graph = new window.mxGraph(div);
    try {
      stylesheet(graph);
      graph.foldingEnabled = false;                         // no folding icons (an image mxGraph would fetch)
      graph.convertValueToString = function (cell) {        // <object label="…"> of draw.io files: the label, as draw.io reads it
        var v = cell.value;
        if (v && v.nodeType === 1) {
          return v.getAttribute('label') || '';
        }
        return window.mxGraph.prototype.convertValueToString.apply(this, arguments);
      };
      graph.setEnabled(false);
      graph.setHtmlLabels(true);
      var x = window.mxUtils.parseXml(xml);
      new window.mxCodec(x).decode(x.documentElement, graph.getModel());
      var b = graph.getGraphBounds();
      var s = maxScale || 1;
      border = (border === undefined) ? 4 : border;
      if (b.width > 0 && b.height > 0) {
        s = Math.min(s, maxW / (b.width + 8), maxH / (b.height + 8));
      }
      var NS = window.mxConstants.NS_SVG;
      var svg = doc.createElementNS(NS, 'svg');
      var w = Math.ceil(b.width * s + 2 * border), h = Math.ceil(b.height * s + 2 * border);
      svg.setAttribute('width', w + 'px');
      svg.setAttribute('height', h + 'px');
      svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
      var g = doc.createElementNS(NS, 'g');
      svg.appendChild(g);
      var canvas = new window.mxSvgCanvas2D(g);
      canvas.translate(Math.floor(border / s - b.x), Math.floor(border / s - b.y));
      canvas.scale(s);
      new window.mxImageExport().drawState(graph.getView().getState(graph.getModel().getRoot()), canvas);
      return svg;
    } finally {
      graph.destroy();
      div.parentNode.removeChild(div);
    }
  }

  window.OpenPnIDDraw = {svgOf: svgOf, ready: ready};

  function attr(text) {
    return String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  }

  // the pictures of the box Symbol
  function drawBox() {
    var spans = document.querySelectorAll('.symdraw[data-style]');
    for (var i = 0; i < spans.length; i++) {
      var el = spans[i];
      if (el.getAttribute('data-done')) {
        continue;
      }
      var w = Number(el.getAttribute('data-w')) || 40, h = Number(el.getAttribute('data-h')) || 40;
      var xml = '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="2" vertex="1" parent="1" style="' +
        attr(el.getAttribute('data-style')) + '"><mxGeometry x="0" y="0" width="' + w + '" height="' + h + '" as="geometry"/></mxCell></root></mxGraphModel>';
      try {
        el.appendChild(svgOf(xml, 150, 84, 2));
        el.setAttribute('data-done', '1');
      } catch (e) {
        el.textContent = '?';
      }
    }
  }

  // the preview of the item
  function preview() {
    var box = document.getElementById('symprev');
    var form = document.querySelector('form[data-symprev]');
    if (!box || !form) {
      return;
    }
    document.body.classList.add('has-symprev');
    var target = document.getElementById('symprev-g');
    var m = window.location.pathname.match(/^\/p\/[^\/]+/);
    var url = (m ? m[0] : '') + '/symbol-preview';
    var timer = null, seq = 0;

    function refresh() {
      var mine = ++seq;
      var body = new URLSearchParams(new FormData(form));
      body.append('_action', form.getAttribute('action') || '');
      fetch(url, {method: 'POST', body: body, headers: {'Content-Type': 'application/x-www-form-urlencoded'}})
        .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
        .then(function (xml) {
          if (mine !== seq) {
            return;
          }
          var svg = svgOf(xml, 240, 420, 2.5);
          target.textContent = '';
          target.appendChild(svg);
        })
        .then(function () {                                  // 0.15.24: the list of the nozzles of the class, from the same fields
          var list = document.getElementById('symprev-noz');
          if (!list || mine !== seq) {
            return null;
          }
          return fetch(url.replace(/symbol-preview$/, 'symbol-nozzles'), {method: 'POST', body: body, headers: {'Content-Type': 'application/x-www-form-urlencoded'}})
            .then(function (r) { return r.ok ? r.text() : null; })
            .then(function (h) { if (h !== null && mine === seq) { list.innerHTML = h; } });
        })
        .catch(function () {
          if (mine === seq) {
            target.textContent = '—';
          }
        });
    }

    function later() {
      if (timer) {
        window.clearTimeout(timer);
      }
      timer = window.setTimeout(refresh, 250);
    }
    form.addEventListener('input', later);
    form.addEventListener('change', later);
    form.addEventListener('click', function (e) {          // + row, × of a row: the table changes without an input event
      if (e.target && e.target.closest && e.target.closest('button, a')) {
        later();
      }
    });
    refresh();
  }

  function start() {
    if (!ready()) {
      return;
    }
    drawBox();
    preview();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
}());
