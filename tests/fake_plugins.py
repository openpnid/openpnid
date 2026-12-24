"""0.15.124: fake plugins for tests/test_plugins.py — one good, and one for every way a plugin is refused (they are given to the
program with OPENPNID_PLUGINS=fake_plugins:good,…; never installed)."""


class _Costing:
    """What a plugin offers for parts_costing (the corporate box): here only the answer 'not available'."""

    def available(self):
        return False


def _count(ctx, params):
    """An operation of the plugin: it reads through its context (never the database)."""
    eq = ctx.read("equipment", {})
    return {"data": {"equipment": len((eq.get("data") or {}).get("equipment", [])) if eq.get("ok") else -1}}


class good:
    MANIFEST = {"name": "fakeplug", "version": "1.0", "plugin_api": 1, "core_min": "0.15.0", "rights": ["read", "propose", "extend"],
                "offers": ["parts_costing", "operations", "checks", "help", "review_rules"], "licence": "AGPL-3.0-or-later", "author": "the tests"}

    @staticmethod
    def review_rules():
        return {"classes": {"TK": {"fakeplug.tank-colour": {"type": "text_only", "severity": "info", "draft": True, "title": "colour of the tank",
                                                            "why": "a rule a fake plugin adds"},
                                   "tank-vent-drain": {"severity": "info"}}},          # refused: a plugin never changes a rule of OpenPnID
                "disable": ["tank-vent-drain"]}                                          # ignored

    @staticmethod
    def parts_costing():
        return _Costing()

    @staticmethod
    def operations():
        return [{"name": "count_equipment", "summary": "how many equipment the project has", "fn": _count},
                {"name": "wipe", "kind": "destructive", "summary": "refused: an operation of a plugin reads", "fn": _count},
                {"name": "Bad Name", "fn": _count}]

    @staticmethod
    def checks():
        return lambda ctx: ["every equipment should have a colour (a check of the fake plugin)"]

    @staticmethod
    def help():
        from pathlib import Path
        return Path(__file__).resolve().parent / "fake_plugin_help"


class reader:
    MANIFEST = {"name": "readonly", "version": "0.1", "plugin_api": 1, "core_min": "0.15.0", "rights": ["read", "network"], "offers": []}


class too_new:
    MANIFEST = {"name": "toonew", "version": "2.0", "plugin_api": 2, "core_min": "0.15.0", "rights": [], "offers": []}


class old_core:
    MANIFEST = {"name": "oldcore", "version": "1.0", "plugin_api": 1, "core_min": "9.0", "rights": [], "offers": []}


class classes:
    MANIFEST = {"name": "classy", "version": "1.0", "plugin_api": 1, "core_min": "0.15.0", "rights": ["extend"], "offers": ["classes"]}


class policy:
    MANIFEST = {"name": "acme", "version": "1.0", "plugin_api": 1, "core_min": "0.15.0", "rights": ["policy"], "offers": ["phase_policy"]}


class broken:
    @staticmethod
    def MANIFEST():
        raise RuntimeError("broken on purpose")


class twin:
    MANIFEST = dict(good.MANIFEST)


def _page_home(ctx, query):
    eq = ctx.read("equipment", {})
    n = len((eq.get("data") or {}).get("equipment", [])) if eq.get("ok") else -1
    return f"<p>Equipment in the project: <b>{n}</b>.</p>"


def _page_fail(ctx, query):
    raise RuntimeError("a page that breaks")


def _export_list(ctx, folder):
    eq = ctx.read("equipment", {})
    names = [e.get("name", "") for e in (eq.get("data") or {}).get("equipment", [])]
    (folder / "equipment.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    return ["equipment.txt"]


def _export_escape(ctx, folder):
    return ["../../outside.txt"]          # names a file outside its folder: refused


class pager:
    """0.15.129: pages of the dashboard and exports (rights extend and data)."""
    MANIFEST = {"name": "pager", "version": "1.0", "plugin_api": 1, "core_min": "0.15.0", "rights": ["read", "extend", "data"],
                "offers": ["pages", "exports"], "licence": "AGPL-3.0-or-later", "author": "the tests"}

    @staticmethod
    def pages():
        return [{"path": "", "title": "Summary", "fn": _page_home}, {"path": "broken", "title": "Broken", "fn": _page_fail},
                {"path": "Bad Path", "title": "x", "fn": _page_home}]

    @staticmethod
    def exports():
        return [{"name": "equipment_list", "title": "Equipment names", "fn": _export_list},
                {"name": "escape", "title": "Refused", "fn": _export_escape}]


class exports_without_data:
    MANIFEST = {"name": "nodata", "version": "1.0", "plugin_api": 1, "core_min": "0.15.0", "rights": ["extend"], "offers": ["exports"]}
