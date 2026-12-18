// 0.15.57 (point 54): the suggestions of 'from' and 'to' of a line follow the typical chosen in the form. The page carries one
// datalist for the plant (nozzles TAG:N, terminals, ports of the instances) and one per typical (TYPICAL.role:N, port:CODE);
// choosing a typical switches the list of the two fields, '—' goes back to the plant.
(function () {
  function go() {
    var sel = document.getElementById('f-typical');
    if (!sel) return;
    function update() {
      var id = sel.value ? 'dl-ends-typ-' + sel.value : 'dl-ends-plant';
      if (!document.getElementById(id)) id = 'dl-ends-plant';
      ['f-from', 'f-to'].forEach(function (n) {
        var inp = document.getElementById(n);
        if (inp && inp.hasAttribute('data-ends')) inp.setAttribute('list', id);
      });
      var note = document.getElementById('ends-note');
      if (note) note.style.display = sel.value ? '' : 'none';
    }
    sel.addEventListener('change', update);
    update();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
})();
