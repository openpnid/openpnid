"""0.14.0 — the operations of OpenPnID: one door for the dashboard, the command line and an AI. See core.py.

    from openpnid import ops
    ops.run(root, "item_add", {"equipment": 3, "class": "PU", "name": "Feed pump"}, actor="ai:claude", preview=True)
    ops.describe_ops()          every operation with its parameters
"""

from . import assistant, batch, classes, confirm, control, fixes, group, import_ops, piping_ops, structure, balance_ops, blueprint_ops, projects, manoeuvres, parts, parts_project, placing, read, reducers, replay, review, roles, session, settings, setup, sheet_image, sheet_import, sheets, workflow, write          # noqa: F401 — importing them fills the registry
from .core import REGISTRY, Actor, OpError, describe_ops, run          # noqa: F401
from .. import parts_costing as _pc
_pc.register_ops()          # 0.15.69: the operations of OpenPnID Corporate, when it is installed (BOM, quote…)
