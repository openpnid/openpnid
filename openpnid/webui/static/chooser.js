/* OpenPnID dashboard — the chooser (webui/chooser.py): the candidates of a field in a table, in a <dialog> opened by a button.
 * Plain JavaScript, no library. The table is filtered and sorted by tables.js like every other table.
 *   <dialog class='chooser' data-field='f-pv' data-mode='replace|append'>   the field the choice goes to
 *   <tr data-pick='30010TT001'>                                            a click on the row chooses it
 * replace: the value of the field becomes the choice; append: the choice is added as a new line of the textarea (quoted when it
 * has a space; not twice). A row with a form of its own (a choice that is posted: Mount, Connect) is left to its form.
 * The box 'show all' (input[data-more]) shows the rows of class 'more' (the other free ones: not the usual for this object), in a
 * dialog or in a <div class='chooser'> of a page. */
(function () {
  function pick(dlg, value) {
    var f = document.getElementById(dlg.dataset.field);
    if (!f) return;
    if (dlg.dataset.mode === 'append') {
      var v = /\s/.test(value) ? '"' + value + '"' : value;
      var cur = f.value.replace(/\s+$/, '');
      var have = cur ? cur.split('\n').map(function (s) { return s.trim().split(/\s+/)[0]; }) : [];
      if (have.indexOf(v) < 0 && have.indexOf(value) < 0) f.value = (cur ? cur + '\n' : '') + v;
    } else {
      f.value = value;
    }
    f.dispatchEvent(new Event('change', { bubbles: true }));
    dlg.close();
    f.focus();
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest) return;
    var tr = e.target.closest('dialog.chooser tr[data-pick]');
    if (tr && !e.target.closest('form')) {
      e.preventDefault();
      pick(tr.closest('dialog'), tr.getAttribute('data-pick'));
    }
  });
  // 0.15.23: a form with <input type='hidden' data-pos='ID'> takes the value of the menu ID when it is sent (after… of the pickers)
  document.addEventListener('submit', function (e) {
    var inp = e.target.querySelector && e.target.querySelector('input[data-pos]');
    var sel = inp && document.getElementById(inp.getAttribute('data-pos'));
    if (sel) inp.value = sel.value;
    // 0.16.40 (issue #5): <input type='hidden' data-copy='ID'> takes the value of the menu ID too (role of the tap)
    var all = e.target.querySelectorAll ? e.target.querySelectorAll('input[data-copy]') : [];
    for (var i = 0; i < all.length; i++) {
      var src = document.getElementById(all[i].getAttribute('data-copy'));
      if (src) all[i].value = src.value;
    }
  }, true);
  document.addEventListener('change', function (e) {
    var cb = e.target;
    if (cb.matches && cb.matches('.chooser input[data-more]')) cb.closest('.chooser').classList.toggle('all', cb.checked);
  });
})();
