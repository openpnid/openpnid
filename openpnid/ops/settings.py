"""0.14.3 — the settings of the project through the operations (the tab Settings of the dashboard uses the same ones).
The rules are in openpnid/settings.py; this computer's settings (drawio) are refused to an AI."""

from __future__ import annotations

import copy

from .. import settings as st
from ..i18n import _
from .core import OpError, op


@op("settings", "read", "The settings of the project: name, client, language of the documents, start date, revision; the format of the new sheets "
                        "of the P&ID, how the caps are drawn (hidden | symbol) and the title block (document status, legal owner, company, contacts, owner note); the line settings (master "
                        "case, speaking name, P&ID label); automatic snapshot and libraries; draw.io on this computer.", group="read")
def settings(ws, p, preview):
    return {"data": st.read(ws.root, ws.data("piping"))}


@op("settings_set", "write", "Changes settings of the project. values = {section: {key: value}} with the sections and keys that the operation "
                             "'settings' returns: project (not the code; goal = what the project wants to get, 0.14.7), drawings (sheet_format, caps, title_block), lines, program. Only what is "
                             "named changes. The drawings show it at the next Generate.", group="build",
    params={"values": {"type": "object", "description": "{project: {...}, drawings: {sheet_format, caps, title_block: {...}}, lines: {...}, program: {...}}"}},
    required=("values",))
def settings_set(ws, p, preview):
    piping = ws.data("piping")
    target = copy.deepcopy(piping) if preview else piping
    try:
        res = st.apply(ws.root, p["values"], target, user=ws.actor.label, ai=ws.actor.is_ai, preview=preview)
    except ValueError as e:
        raise OpError("refused", str(e.args[0] if e.args else e)) from None
    if not res["changes"]:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": res["changes"]}
    if res["piping"]:
        target.setdefault("level", "PIPING")
        ws.save("piping", _("settings of the lines"))
        ws.load("piping")
    else:
        ws.reopen()                                   # project.json changed: the database follows it (name, client, revision)
    return {"changes": res["changes"]}
