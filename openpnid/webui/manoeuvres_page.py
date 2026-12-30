"""0.15.49 (point 49b) — the manoeuvres in the dashboard: a box *Manoeuvres* on the form of a line (above Along the line) and
*Move to…* beside 'mounted on' of an item; the page /manoeuvre shows the preview of the operation (the order before → after, what
the drawing will do) and Apply runs it. The operations are those an AI calls (openpnid/ops/manoeuvres.py)."""

from __future__ import annotations

import html
from urllib.parse import urlencode

from ..i18n import _

E = html.escape
OPS = {"inline_move": ("tag", "before", "after", "swap_with", "line_index"),
       "inline_transfer": ("tag", "to_line", "before", "after"),
       "mount_move": ("item", "on"),
       "line_reconnect": ("line", "end", "to"),
       "line_disconnect": ("line", "end"),
       "reducer_add": ("line", "around", "dn", "reducer_type"),
       "replace_item": ("tag", "class", "name")}


def titles() -> dict:
    return {"inline_move": _("Move along the line"), "inline_transfer": _("Move to another line"),
            "mount_move": _("Mount elsewhere"), "line_reconnect": _("Reconnect an end of the line"),
            "line_disconnect": _("Disconnect an end of the line"),
            "reducer_add": _("Another size around"),
            "replace_item": _("Replace with an object of another class")}


def params(q: dict) -> tuple[str | None, dict]:
    """The operation and its parameters from a query or a form (empty fields left out)."""
    name = q.get("op")
    if name not in OPS:
        return None, {}
    p = {}
    for k in OPS[name]:
        v = str(q.get(k) or "").strip()
        if v:
            p[k] = int(v) if k in ("line_index", "dn") and v.lstrip("-").isdigit() else v
    if name == "reducer_add" and isinstance(p.get("around"), str):
        p["around"] = [x.strip() for x in p["around"].split(",") if x.strip()]
        if q.get("to_last") and q["to_last"] not in p["around"]:
            p["around"].append(q["to_last"].strip())
    if name == "inline_move" and p.get("how") is None and q.get("how") in ("before", "after", "swap_with") and q.get("other"):
        p[q["how"]] = q["other"].strip()
    if name == "inline_transfer" and q.get("how") in ("before", "after") and q.get("other"):
        p[q["how"]] = q["other"].strip()
    return name, p


def line_box(seq_keys: list, inline_keys: list, index: int, line_name: str, back: str) -> str:
    """The box Manoeuvres of the form of a line: move an in-line object before / after / swapped with an element, move it to
    another line, reconnect an end. Each opens the page of the preview first."""
    if not back:
        return ""
    t = titles()

    def sel(name, keys):
        return f"<select name='{name}'>" + "".join(f"<option value='{E(k)}'>{E(k)}</option>" for k in keys) + "</select>"
    hid = f"<input type='hidden' name='back' value='{E(back)}'>"
    rows = []
    if inline_keys:
        rows.append(f"<form method='get' action='/manoeuvre' class='inline'>{hid}<input type='hidden' name='op' value='inline_move'>"
                    f"<input type='hidden' name='line_index' value='{index}'><b>{E(t['inline_move'])}:</b> {sel('tag', inline_keys)} "
                    f"<select name='how'><option value='before'>{E(_('before'))}</option><option value='after'>{E(_('after'))}</option>"
                    f"<option value='swap_with'>{E(_('exchanged with'))}</option></select> {sel('other', seq_keys)} "
                    f"<button class='btn sec'>{E(_('Preview…'))}</button></form>")
        rows.append(f"<form method='get' action='/manoeuvre' class='inline'>{hid}<input type='hidden' name='op' value='inline_transfer'>"
                    f"<b>{E(t['inline_transfer'])}:</b> {sel('tag', inline_keys)} {E(_('to the line'))} <input name='to_line' size='8' placeholder='0012'> "
                    f"<button class='btn sec'>{E(_('Preview…'))}</button></form>")
        rows.append(f"<form method='get' action='/manoeuvre' class='inline'>{hid}<input type='hidden' name='op' value='reducer_add'>"      # 0.17.3
                    f"<input type='hidden' name='line' value='#{index}'><b>{E(t['reducer_add'])}:</b> {sel('around', inline_keys)} {E(_('to'))} "
                    f"{sel('to_last', inline_keys)} DN <input name='dn' size='5' placeholder='50'> "
                    f"<button class='btn sec' title='{E(_('a reducer on each side: the line becomes three lines, each with its size'))}'>{E(_('Preview…'))}</button></form>")
    rows.append(f"<form method='get' action='/manoeuvre' class='inline'>{hid}<input type='hidden' name='op' value='line_reconnect'>"
                f"<input type='hidden' name='line' value='#{index}'><b>{E(t['line_reconnect'])}:</b> "
                f"<select name='end'><option value='from'>from</option><option value='to'>to</option></select> {E(_('to'))} "
                f"<input name='to' size='16' placeholder='TAG:N3'> <button class='btn sec'>{E(_('Preview…'))}</button></form>")
    return (f"<details class='manoeuvres'><summary>{E(_('Manoeuvres'))}</summary><p class='help'>"
            f"{E(_('Changes of the line that the next Generate draws without spoiling the P&ID: two objects that exchange places exchange them in the drawing; an object moved further is placed again between its new neighbours; only the pieces that change are drawn again. A preview first.'))}"
            f"</p>" + "".join(f"<div style='margin:4px 0'>{r}</div>" for r in rows) + "</details>")


def page(name: str, p: dict, preview: dict, back: str) -> str:
    """The preview of a manoeuvre, then Apply."""
    t = titles()
    out = f"<p><b>{E(t.get(name, name))}</b></p>"
    if not preview.get("ok"):
        out += f"<p class='err'>{E(preview['error']['message'])}</p>"
        return out + f"<p><a class='btn sec' href='{E(back or '/')}'>{E(_('back'))}</a></p>"
    out += "<ul>" + "".join(f"<li>{E(c)}</li>" for c in preview.get("changes", [])) + "</ul>"
    for w in preview.get("warnings", []):
        out += f"<p class='warn'>{E(w)}</p>"
    hid = "".join(f"<input type='hidden' name='{E(k)}' value='{E(','.join(v) if isinstance(v, list) else str(v))}'>" for k, v in p.items())
    return out + (f"<form method='post' action='/manoeuvre'><input type='hidden' name='op' value='{E(name)}'>{hid}"
                  f"<input type='hidden' name='back' value='{E(back)}'><button class='btn'>{E(_('Apply'))}</button> "
                  f"<a class='btn sec' href='{E(back or '/')}'>{E(_('Cancel'))}</a></form>"
                  f"<p class='help'>{E(_('Apply saves and loads the model; then Generate the P&ID.'))}</p>")


def move_link(ref: str, back: str) -> str:
    """Mount elsewhere…, beside 'mounted on' of an item that is mounted."""
    return f"<a class='btn sec' href='/manoeuvre?{E(urlencode({'op': 'mount_move', 'item': ref, 'back': back}))}'>{E(_('Mount elsewhere…'))}</a>"


def replace_link(tag: str, back: str) -> str:
    """0.15.50 (point 49c): Replace…, in the form of a plain item."""
    return f"<a class='btn sec' href='/manoeuvre?{E(urlencode({'op': 'replace_item', 'tag': tag, 'back': back}))}'>{E(_('Replace with another class…'))}</a>"


def ask_class_page(p: dict, back: str, classes: list) -> str:
    opts = "".join(f"<option value='{E(c)}'>{E(c)} {E(n)}</option>" for c, n in classes)
    return (f"<p><b>{E(titles()['replace_item'])}</b></p><form method='get' action='/manoeuvre'><input type='hidden' name='op' value='replace_item'>"
            f"<input type='hidden' name='tag' value='{E(p.get('tag', ''))}'><input type='hidden' name='back' value='{E(back)}'>"
            f"<p>{E(p.get('tag', ''))} → <select name='class'>{opts}</select> <button class='btn'>{E(_('Preview…'))}</button></p></form>"
            f"<p class='help'>{E(_('A class changed is a new object: a new tag, the old one goes to the trash (Restore puts it back). The preview says what passes to the new one and what is to redo.'))}</p>")


def ask_page(name: str, p: dict, back: str) -> str:
    """mount_move without its target: where to."""
    return (f"<p><b>{E(titles()['mount_move'])}</b></p><form method='get' action='/manoeuvre'><input type='hidden' name='op' value='mount_move'>"
            f"<input type='hidden' name='item' value='{E(p.get('item', ''))}'><input type='hidden' name='back' value='{E(back)}'>"
            f"<p>{E(p.get('item', ''))} {E(_('on'))} <input name='on' size='18' placeholder='30010TK001:N7 · L0012 · L0012:T1'> "
            f"<button class='btn'>{E(_('Preview…'))}</button></p></form>"
            f"<p class='help'>{E(_('A nozzle of an object (TAG:N7, or its role), a new tap on a line (L0012) or an open tap (L0012:T1).'))}</p>")
