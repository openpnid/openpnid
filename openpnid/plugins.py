"""0.15.124 (point 81 of the list, step 1): plugins — Python packages that add to OpenPnID, found through ONE door.

The core keeps the data, the plugins do things. A plugin is a guest: it reads, proposes and adds, it never decides for a person and
never touches the fixed core (hierarchy, tags, classes, states, the schema, the model files outside its own space, the trash, the
audit). The rules are in the help chapter *Plugins* and in docs/DEVELOPER.md.

How a plugin is found
    the entry point group `openpnid.plugins` of an installed package (pyproject.toml:
    [project.entry-points."openpnid.plugins"] acme = "acme_openpnid:plugin"), or, for development and the tests, the variable
    OPENPNID_PLUGINS = "module:attribute,module:attribute". The object found is the plugin: it has a MANIFEST (a dict) and the
    factories of what it offers.

The manifest
    name (lower case, unique), version, plugin_api (this core speaks 1), core_min (and core_max, optional: versions of OpenPnID),
    rights (read, propose, extend, data, network, run_programs, drawing_engine; policy is reserved to the corporate package), offers
    (phase_policy, parts_costing — the extension points of before; 0.15.125: operations, checks, help), licence, author, requires
    (other plugins it needs). A plugin never offers classes: a class of the catalog comes with its
    drawing, nozzles and datasheet, and enters only the standard catalog.

Installed is not active
    a plugin found is only listed; the person activates it on this computer (Settings › Plugins, `openpnid plugins enable NAME`) after
    seeing the rights it asks for. The list of the active plugins is in the user's config.json (`plugins`), not in the project.

Errors are isolated
    a plugin that cannot be loaded, is too old or too new, asks for a plugin_api this core does not speak, a right it may not have, or
    offers classes, is not used: it is listed with the reason (Settings, `openpnid plugins`, a warning of the Check when it is active),
    and the program goes on.

What a plugin gets
    `context(root, name)`: reads through the read operations and changes through the operations, as the actor `plugin:<name>` — with
    the limits of an AI (values proposed, never confirmed, removals wait for a person, never tags, classes, hierarchy or safety values),
    and only the doors of the rights it was given. No database object, no file of the project.
"""

from __future__ import annotations

import importlib
import os
import re
from dataclasses import dataclass, field

from .i18n import _

PLUGIN_API = 1
RIGHTS = ("read", "propose", "extend", "data", "network", "run_programs", "drawing_engine", "policy")
SHOWN_RED = ("network", "run_programs")                 # said in red before the activation (P3)
RESERVED = {"policy": ("corporate",)}                   # P4: the right policy is only for the corporate package of OpenPnID
OFFERS = ("phase_policy", "parts_costing", "operations", "checks", "help", "review_rules", "pages", "exports",    # 0.15.125–129 (step 2)
          "importers")                                  # 0.16.15 (point 89): a file read into a DEXPI 2.0.1 proposal
OFFER_RIGHT = {"phase_policy": "policy", "parts_costing": "extend", "operations": "extend", "checks": "extend", "help": "extend",
               "review_rules": "extend", "pages": "extend", "exports": "extend", "importers": "extend"}
OFFER_ALSO = {"exports": "data", "importers": "data"}   # 0.15.129: an export writes files — in the folder plugins/<name>/ of the project
#                                                         0.16.15: an importer writes its reading (DEXPI) there too
PAGE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
OP_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
FORBIDDEN_OFFERS = ("classes",)                         # P5: never new classes from a plugin
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


@dataclass
class Plugin:
    name: str
    source: str                                         # the entry point or the module:attribute it came from
    obj: object = None
    manifest: dict = field(default_factory=dict)
    error: str = ""
    active: bool = False
    notes: list = field(default_factory=list)          # 0.15.125: what of its offers was left out, and why

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def rights(self) -> list:
        return [r for r in self.manifest.get("rights") or [] if r in RIGHTS]

    @property
    def offers(self) -> list:
        return [o for o in self.manifest.get("offers") or [] if o in OFFERS]

    def as_dict(self) -> dict:
        m = self.manifest
        return {"name": self.name, "version": m.get("version", ""), "plugin_api": m.get("plugin_api"), "rights": self.rights, "offers": self.offers,
                "licence": m.get("licence") or m.get("license") or "", "author": m.get("author", ""), "source": self.source,
                "active": self.active, "ok": self.ok, "error": self.error, "notes": list(self.notes), "network": "network" in self.rights,
                "run_programs": "run_programs" in self.rights}


def _version(text) -> tuple:
    out = []
    for p in str(text or "0").split("."):
        m = re.match(r"\d+", p)
        out.append(int(m.group()) if m else 0)
    return tuple(out + [0] * (3 - len(out)))


def check_manifest(m, name_hint: str = "") -> str:
    """'' when the manifest can be used by this core, else the reason (English, for the person and the developer)."""
    from . import __version__
    if not isinstance(m, dict):
        return _("it has no MANIFEST (a dict with name, version, plugin_api, core_min, rights, offers)")
    name = str(m.get("name") or "")
    if not NAME_RE.match(name):
        return _("its name '{name}' is not a plugin name (lower case letters, digits and _, starting with a letter)").format(name=name or name_hint)
    api = m.get("plugin_api")
    if not isinstance(api, int) or api < 1:
        return _("it says no plugin_api (an integer: this OpenPnID speaks {api})").format(api=PLUGIN_API)
    if api > PLUGIN_API:
        return _("it needs plugin_api {need}, this OpenPnID speaks {api}: update OpenPnID").format(need=api, api=PLUGIN_API)
    if _version(m.get("core_min")) > _version(__version__):
        return _("it needs OpenPnID {need} or newer, this is {have}: update OpenPnID").format(need=m.get("core_min"), have=__version__)
    if m.get("core_max") and _version(__version__) > _version(m.get("core_max")):
        return _("it is made for OpenPnID up to {max}, this is {have}: update the plugin").format(max=m.get("core_max"), have=__version__)
    unknown = [r for r in m.get("rights") or [] if r not in RIGHTS]
    if unknown:
        return _("it asks for rights that do not exist: {rights} (the rights: {known})").format(rights=", ".join(map(str, unknown)), known=", ".join(RIGHTS))
    for right, who in RESERVED.items():
        if right in (m.get("rights") or []) and name not in who:
            return _("it asks for the right {right}, reserved to the corporate package of OpenPnID").format(right=right)
    bad = [o for o in m.get("offers") or [] if o in FORBIDDEN_OFFERS]
    if bad:
        return _("it offers new classes: a plugin never adds classes (a class enters only the standard catalog, with its drawing, nozzles and datasheet)")
    unknown = [o for o in m.get("offers") or [] if o not in OFFERS]
    if unknown:
        return _("it offers {offers}, which this OpenPnID does not know (it knows: {known})").format(offers=", ".join(map(str, unknown)), known=", ".join(OFFERS))
    for o in m.get("offers") or []:
        for need in (OFFER_RIGHT.get(o), OFFER_ALSO.get(o)):
            if need and need not in (m.get("rights") or []):
                return _("it offers {offer} without asking for the right {right}").format(offer=o, right=need)
    return ""


def _sources() -> list:
    """[(source text, loader)] — the entry points of the group openpnid.plugins, then OPENPNID_PLUGINS."""
    out = []
    try:
        from importlib.metadata import entry_points
        for ep in entry_points(group="openpnid.plugins"):
            out.append((f"{ep.name} = {ep.value}", ep.load))
    except Exception:                  # noqa: BLE001 — a broken installation of packages must not stop the program
        pass
    for item in (os.environ.get("OPENPNID_PLUGINS") or "").split(","):
        item = item.strip()
        if ":" in item:
            mod, _sep, attr = item.partition(":")
            out.append((item, lambda mod=mod, attr=attr: getattr(importlib.import_module(mod), attr)))
    return out


_found: list | None = None


def discover(refresh: bool = False) -> list:
    """Every plugin installed, loaded or with the reason why not, and whether the person activated it on this computer."""
    global _found
    if _found is not None and not refresh:
        return _found
    active = set(active_names())
    out, names = [], set()
    for source, load in _sources():
        try:
            obj = load()
            m = getattr(obj, "MANIFEST", None)
            if callable(m):
                m = m()
            hint = source.split("=")[0].split(":")[0].strip()
            err = check_manifest(m, hint)
            name = m["name"] if isinstance(m, dict) and NAME_RE.match(str(m.get("name") or "")) else hint
            if not err and name in names:
                err = _("another plugin has the same name")
            p = Plugin(name=str(name), source=source, obj=obj, manifest=m if isinstance(m, dict) else {}, error=err)
        except Exception as exc:       # noqa: BLE001 — isolated: said, not raised
            p = Plugin(name=source.split("=")[0].split(":")[0].strip(), source=source, error=_("it could not be loaded: {error}").format(error=f"{type(exc).__name__}: {exc}"))
        p.active = p.name in active and p.ok
        names.add(p.name)
        out.append(p)
    _found = out
    return out


def reset() -> None:
    """For the tests and after enable / disable: look again."""
    global _found
    _found = None


def find(name: str) -> Plugin | None:
    return next((p for p in discover() if p.name == name), None)


def active_plugins() -> list:
    return [p for p in discover() if p.active]


def broken_active() -> list:
    """Plugins the person activated that cannot be used now (the reason in each)."""
    names = set(active_names())
    return [p for p in discover() if p.name in names and not p.ok]


def active_names() -> list:
    from . import project as prj
    v = prj.user_config().get("plugins") or []
    return [str(x) for x in v] if isinstance(v, list) else []


def set_active(name: str, on: bool) -> list:
    """Activates or switches off a plugin on this computer (config.json › plugins). Returns the active names."""
    import json
    from . import project as prj
    p = find(name)
    if on:
        if p is None:
            raise ValueError(_("there is no plugin {name} installed (openpnid plugins lists them)").format(name=name))
        if not p.ok:
            raise ValueError(_("the plugin {name} cannot be used: {error}").format(name=name, error=p.error))
    cfg = prj.user_config()
    names = [n for n in (cfg.get("plugins") or []) if n != name] + ([name] if on else [])
    cfg["plugins"] = names
    prj.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    prj.CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    reset()
    return names


def offered(what: str):
    """The object an active plugin offers for an extension point (its factory called), or None — the first that answers."""
    for p in active_plugins():
        if what in p.offers:
            try:
                factory = getattr(p.obj, what)
                return factory() if callable(factory) else factory
            except Exception as exc:   # noqa: BLE001 — isolated: switched off for this session, said in the list
                p.error = _("it failed giving {what}: {error}").format(what=what, error=f"{type(exc).__name__}: {exc}")
                p.active = False
    return None


def rights_text(p: Plugin) -> list:
    """The rights a plugin asks for, as the person reads them before activating it."""
    words = {"read": _("read the project (through the read operations)"),
             "propose": _("propose changes through the operations, with the limits of an AI (proposed values, removals approved by a person)"),
             "extend": _("add operations, checks, review rules, help chapters, exports, pages of the dashboard (named after it)"),
             "data": _("keep data of its own (its folder plugins/<name>/ in the project)"),
             "network": _("USE THE INTERNET"),
             "run_programs": _("RUN PROGRAMS of this computer"),
             "drawing_engine": _("be the drawing engine of a project"),
             "policy": _("decide what a person may do with phases and documents (the corporate rule)")}
    return [words[r] for r in p.rights]


# ------------------------------------------------------------------------------------------------- what a plugin is given
class Context:
    """What a plugin is given: the operations, as plugin:<name>, within the rights it was activated with. No database, no files."""

    def __init__(self, root, plugin: Plugin):
        self.root = root
        self.plugin = plugin
        self.actor = f"plugin:{plugin.name}"

    @property
    def folder(self):
        """0.15.129: the folder of the plugin in the project, plugins/<name>/ (right data) — the only place its exports write; None
        without the right. Created on first use."""
        from pathlib import Path
        if "data" not in self.plugin.rights or self.root is None:
            return None
        return Path(self.root) / "plugins" / self.plugin.name

    def read(self, op: str, params: dict | None = None) -> dict:
        from .ops import core
        if "read" not in self.plugin.rights:
            return {"ok": False, "error": {"code": "no_right", "message": _("the plugin {name} has not the right read").format(name=self.plugin.name)}}
        o = core.REGISTRY.get(op)
        if o is None or o.kind != "read":
            return {"ok": False, "error": {"code": "not_a_read", "message": _("{op} is not an operation that reads").format(op=op)}}
        return core.run(self.root, op, params or {}, actor=self.actor)

    def run(self, op: str, params: dict | None = None, preview: bool = False) -> dict:
        from .ops import core
        if "propose" not in self.plugin.rights:
            return {"ok": False, "error": {"code": "no_right", "message": _("the plugin {name} has not the right propose").format(name=self.plugin.name)}}
        return core.run(self.root, op, params or {}, actor=self.actor, preview=preview)


def context(root, name: str) -> Context:
    p = find(name)
    if p is None or not p.active:
        raise ValueError(_("the plugin {name} is not active on this computer").format(name=name))
    return Context(root, p)


# ------------------------------------------------------------------------------------------------- step 2: light hooks (0.15.125)
def _ask(p: Plugin, what: str):
    """What an active plugin gives for a hook (its factory called), or None — a failure switches it off for the session, said."""
    if not p.active or what not in p.offers:
        return None
    try:
        f = getattr(p.obj, what)
        return f() if callable(f) else f
    except Exception as exc:           # noqa: BLE001 — isolated
        p.error = _("it failed giving {what}: {error}").format(what=what, error=f"{type(exc).__name__}: {exc}")
        p.active = False
        return None


def operations() -> dict:
    """{'<plugin>.<name>': ops.core.Op} — the operations the active plugins offer. Each reads only: it is given the Context of its
    plugin (read operations, never the database), and is named after the plugin, so it never takes the place of one of OpenPnID.
    A plugin changes the project with Context.run, outside its operations. A spec that does not fit is left out and said."""
    from .ops.core import Op
    out: dict = {}
    for p in active_plugins():
        specs = _ask(p, "operations") or []
        for spec in specs if isinstance(specs, (list, tuple)) else []:
            name = str((spec or {}).get("name") or "")
            fn = (spec or {}).get("fn")
            if not OP_NAME_RE.match(name) or not callable(fn):
                p.notes.append(_("operation '{name}' left out: a name of lower case letters, digits and _, and its function").format(name=name))
                continue
            if (spec.get("kind") or "read") != "read":
                p.notes.append(_("operation '{name}' left out: an operation of a plugin reads (it changes the project with run, as plugin:{plugin})").format(name=name, plugin=p.name))
                continue

            def call(ws, params, preview, fn=fn, plugin=p):
                return fn(Context(ws.root, plugin), params) or {}
            full = f"{p.name}.{name}"
            out[full] = Op(full, "read", "[" + _("plugin {name}").format(name=p.name) + "] " + str(spec.get("summary") or ""),
                           dict(spec.get("params") or {}), tuple(spec.get("required") or ()), call, "plugins")
    return out


def operation(name: str):
    return operations().get(name) if "." in (name or "") else None


def check_findings(root) -> list[str]:
    """The warnings the active plugins add to the Check: each starts with the name of its plugin; a plugin never removes one of OpenPnID."""
    out = []
    for p in active_plugins():
        if "checks" not in p.offers:
            continue
        fn = _ask(p, "checks")
        if not callable(fn):
            continue
        try:
            for msg in fn(Context(root, p)) or []:
                out.append(f"[{p.name}] {msg}")
        except Exception as exc:       # noqa: BLE001
            out.append(_("plugin {name}: its check failed — {error}").format(name=p.name, error=f"{type(exc).__name__}: {exc}"))
    return out


def help_dirs() -> list:
    """Folders of the help chapters the active plugins bring (*.md with the front matter of the help)."""
    from pathlib import Path
    out = []
    for p in active_plugins():
        d = _ask(p, "help")
        if d and Path(d).is_dir():
            out.append(Path(d))
    return out


def rules_of(p: Plugin):
    """0.15.126: the design rules a plugin offers (a level of design_rules.json), or None."""
    return _ask(p, "review_rules")


# ------------------------------------------------------------------------------------------------- step 2: pages and exports (0.15.129)
def pages() -> dict:
    """{plugin name: [{path, title, fn}]} — the pages of the dashboard the active plugins offer, at /plugin/<name>/<path> (path '' =
    its first page). A page READS: fn(context, query) returns the HTML of the body; the dashboard frames it with its menu and the title
    '[<plugin>] <title>'. A spec that does not fit is left out and said."""
    out: dict = {}
    for p in active_plugins():
        specs = _ask(p, "pages") or []
        rows = []
        for spec in specs if isinstance(specs, (list, tuple)) else []:
            path = str((spec or {}).get("path") or "")
            if (path and not PAGE_RE.match(path)) or not callable((spec or {}).get("fn")) or any(r["path"] == path for r in rows):
                p.notes.append(_("page '{path}' left out: a path of lower case letters, digits, - and _ (or empty), once, and its function").format(path=path))
                continue
            rows.append({"path": path, "title": str(spec.get("title") or path or p.name), "fn": spec["fn"]})
        if rows:
            out[p.name] = rows
    return out


def render_page(root, name: str, path: str, query: dict | None = None) -> tuple[str, str] | None:
    """(title, html) of a page of a plugin, or None when the plugin or the page is not there. A page that fails says so (isolated)."""
    import html as _html
    p = find(name)
    rows = pages().get(name) or []
    if p is None or not rows:
        return None
    spec = next((r for r in rows if r["path"] == (path or "")), None) if path else rows[0]
    if spec is None:
        return None
    title = f"[{name}] {spec['title']}"
    try:
        body = spec["fn"](Context(root, p), dict(query or {}))
    except Exception as exc:           # noqa: BLE001 — isolated
        msg = _("the page of the plugin {name} failed: {error}").format(name=name, error=f"{type(exc).__name__}: {exc}")
        return title, f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{_html.escape(msg)}</div>"
    links = " · ".join(f"<a href='/plugin/{name}/{r['path']}'>{_html.escape(r['title'])}</a>" for r in rows)
    note = _("A page of the plugin {name} (it reads the project; changes go through the operations, as plugin:{name}).").format(name=name)
    return title, f"<p class='help'>{_html.escape(note)} {links}</p>" + str(body or "")


def exports() -> dict:
    """{plugin name: [{name, title, fn}]} — the exports the active plugins offer (rights extend and data)."""
    out: dict = {}
    for p in active_plugins():
        specs = _ask(p, "exports") or []
        rows = []
        for spec in specs if isinstance(specs, (list, tuple)) else []:
            n = str((spec or {}).get("name") or "")
            if not OP_NAME_RE.match(n) or not callable((spec or {}).get("fn")) or any(r["name"] == n for r in rows):
                p.notes.append(_("export '{name}' left out: a name of lower case letters, digits and _, once, and its function").format(name=n))
                continue
            rows.append({"name": n, "title": str(spec.get("title") or n), "fn": spec["fn"]})
        if rows:
            out[p.name] = rows
    return out


def run_export(root, name: str, export: str, user: str = "") -> dict:
    """Runs an export of an active plugin: fn(context, folder) writes its files in <project>/plugins/<name>/ (created). Returns
    {folder, files (written or changed, relative to the project)}. Raises ValueError with a sentence for a person: unknown export, a
    path given back outside the folder, a failure of the plugin. A line goes to the audit of the project."""
    from datetime import datetime
    from pathlib import Path
    p = find(name)
    spec = next((r for r in (exports().get(name) or []) if r["name"] == export), None)
    if p is None or spec is None:
        raise ValueError(_("the plugin {name} offers no export {export} (or it is not active on this computer)").format(name=name, export=export))
    ctx = Context(root, p)
    folder = ctx.folder
    folder.mkdir(parents=True, exist_ok=True)

    def snap():
        return {f: f.stat().st_mtime_ns for f in folder.rglob("*") if f.is_file()}
    before = snap()
    try:
        given = spec["fn"](ctx, folder) or []
    except Exception as exc:           # noqa: BLE001 — isolated
        raise ValueError(_("the export {export} of the plugin {name} failed: {error}").format(export=export, name=name, error=f"{type(exc).__name__}: {exc}")) from None
    outside = []
    for g in given if isinstance(given, (list, tuple)) else []:
        gp = Path(g) if Path(g).is_absolute() else folder / g
        try:
            gp.resolve().relative_to(folder.resolve())
        except ValueError:
            outside.append(str(g))
    if outside:
        raise ValueError(_("the export {export} of the plugin {name} names files outside its folder plugins/{name}/: {files} — a plugin writes only there").format(
            export=export, name=name, files=", ".join(outside)))
    after = snap()
    files = sorted(f.relative_to(Path(root)).as_posix() for f, t in after.items() if before.get(f) != t)
    try:
        from .settings import _audit
        _audit(Path(root), user or f"plugin:{name}", f"plugins/{name}/", _("export {export} of the plugin {name}: {n} file(s)").format(export=export, name=name, n=len(files)))
    except Exception:                  # noqa: BLE001 — the audit line must not undo the export
        pass
    return {"folder": folder.relative_to(Path(root)).as_posix(), "files": files, "when": datetime.now().isoformat(timespec="seconds")}


# ------------------------------------------------------------------------------------------------- step 3: importers (0.16.15, point 89)
def importers() -> dict:
    """{plugin name: [{name, title, extensions, fn}]} — the importers the active plugins offer (rights extend and data). An importer
    READS a file (a PDF, an image, the file of another tool) and writes what it finds as DEXPI 2.0.1 (or 1.3 Proteus) in the folder
    plugins/<name>/ of the project: fn(context, source, folder) returns the name of that file. OpenPnID reads it as a proposal; what
    is written in the project goes through the operation dexpi_import, every value proposed (decided on 27/12: \"DEXPI now,
    the package later\" — an open standard is the border between the tools)."""
    out: dict = {}
    for p in active_plugins():
        specs = _ask(p, "importers") or []
        rows = []
        for spec in specs if isinstance(specs, (list, tuple)) else []:
            n = str((spec or {}).get("name") or "")
            if not OP_NAME_RE.match(n) or not callable((spec or {}).get("fn")) or any(r["name"] == n for r in rows):
                p.notes.append(_("importer '{name}' left out: a name of lower case letters, digits and _, once, and its function").format(name=n))
                continue
            exts = [str(x).lower() if str(x).startswith(".") else "." + str(x).lower() for x in (spec.get("extensions") or [])]
            rows.append({"name": n, "title": str(spec.get("title") or n), "extensions": exts, "fn": spec["fn"]})
        if rows:
            out[p.name] = rows
    return out


def run_importer(root, name: str, importer: str, source) -> "Path":
    """Runs an importer of an active plugin on the file `source`: returns the DEXPI file it wrote in <project>/plugins/<name>/.
    Raises ValueError with a sentence for a person: unknown importer, a missing source, a wrong extension, a failure of the plugin,
    a file named outside its folder or that is not there. Nothing of the project changes here."""
    from pathlib import Path
    p = find(name)
    spec = next((r for r in (importers().get(name) or []) if r["name"] == importer), None)
    if p is None or spec is None:
        raise ValueError(_("the plugin {name} offers no importer {importer} (or it is not active on this computer)").format(name=name, importer=importer))
    src = Path(source).expanduser()
    if not src.is_file():
        raise ValueError(_("{file}: no such file").format(file=source))
    if spec["extensions"] and src.suffix.lower() not in spec["extensions"]:
        raise ValueError(_("the importer {importer} of the plugin {name} reads {exts}, not {ext}").format(
            importer=importer, name=name, exts=", ".join(spec["extensions"]), ext=src.suffix or "?"))
    ctx = Context(root, p)
    folder = ctx.folder
    folder.mkdir(parents=True, exist_ok=True)
    try:
        given = spec["fn"](ctx, src, folder)
    except Exception as exc:           # noqa: BLE001 — isolated
        raise ValueError(_("the importer {importer} of the plugin {name} failed: {error}").format(importer=importer, name=name, error=f"{type(exc).__name__}: {exc}")) from None
    out = Path(str(given or "")) if given else None
    if out is not None and not out.is_absolute():
        out = folder / out
    try:
        ok = out is not None and out.resolve().relative_to(folder.resolve()) is not None and out.is_file()
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(_("the importer {importer} of the plugin {name} gave no reading inside its folder plugins/{name}/ ({given})").format(
            importer=importer, name=name, given=given or "—"))
    return out
