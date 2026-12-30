"""0.14.3 — the settings of a project, in one place (tab Settings of the dashboard, operations settings / settings_set).

Where every setting lives:
    project.json › project         name, client, language (of the documents), start (of the Gantt), revision, goal (0.14.7: what
                                   the project wants to get — workflow.json › goals; complete when not set)
    project.json › drawings        sheet_format (of the new sheets of the P&ID), caps (0.15.12: hidden | symbol), history_keep (0.15.33: versions of a drawing kept, 20), title_block: doc_status, legal_owner, company,
                                   company_2 (the two words of the logo), contacts (three lines), owner_note; pid (0.15.31: the look of the
                                   P&ID — scale, color, text: pid/look.py)
    project.json › toolchain       auto_snapshot, pipe_class_library, blueprints, parts, roles_library  (the program, for this project)
    piping model                   master_case, line_name, line_label             (the lines; loaded with the piping model)
    user folder › config.json      drawio, update_check (0.15.127: ask | at_start | never — updates.py), drawio_export (0.16.39: on | off)
                                                                                  (this computer: not in the project folder,
                                                                                   which travels between computers)
The project code is not a setting: it is in the names of the files and in the drawing numbers.
Nothing here is set by an AI on this computer's side (drawio, update_check): the operation refuses it.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

from .i18n import I18N_DIR, _
from .pid.sheets import DEFAULT_FORMAT, FORMATS

TITLE_KEYS = ("doc_status", "legal_owner", "company", "company_2", "contacts", "owner_note")
PROJECT_KEYS = ("name", "client", "language", "start", "revision", "goal", "deliverables", "nozzles", "colour")
NOZZLE_DEPTHS = ("implicit", "named", "detailed")         # 0.14.9: how far the nozzles are detailed
PROGRAM_KEYS = ("auto_snapshot", "pipe_class_library", "blueprints", "parts", "check", "roles_library")
CHECK_WHEN = ("on_request", "after_load")        # 0.15.49 (point 38): when the Check runs
LINE_KEYS = ("master_case", "line_name", "line_label")
COMPUTER_KEYS = ("drawio", "update_check", "drawio_export", "issue_repo")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _package_title_block() -> dict:
    cfg = json.loads((Path(__file__).resolve().parent / "pid" / "a3_titleblock.json").read_text(encoding="utf-8"))
    logo = cfg["title_block"]["logo"]
    return {"doc_status": cfg["defaults"].get("doc_status", "PRELIMINARY"), "legal_owner": cfg["defaults"].get("legal_owner", ""),
            "company": logo.get("wordmark_1", ""), "company_2": logo.get("wordmark_2", ""), "contacts": list(logo.get("contacts", [])),
            "owner_note": logo.get("owner_note", "")}


NEUTRAL_TITLE_BLOCK = {"doc_status": "PRELIMINARY", "legal_owner": "", "company": "", "company_2": "", "contacts": ["", "", ""],
                       "owner_note": "This document is the property of the legal owner. Reproduction or disclosure to third parties without "
                                     "written permission is prohibited."}


def _base_title_block(config: dict) -> dict:
    """0.15.86 (point 69): what the title block shows where the project sets nothing — the package's, or an empty one for a project
    made by openpnid new (drawings.title_block.base = neutral: no company, no contacts)."""
    own = ((config or {}).get("drawings") or {}).get("title_block") or {}
    if own.get("base") == "neutral":
        out = dict(NEUTRAL_TITLE_BLOCK)
        out["contacts"] = list(out["contacts"])
        return out
    return _package_title_block()


LETTERHEAD_15P = ("www.15p.solutions – info@15p.solutions – +39 335 5636 205",
                  "15P solutions – via Palladio 3 - 35020 Maserà di Padova - Italy – VAT 05699940283")


def letterhead_default(config: dict) -> dict:
    """0.15.117: the page header and footer of the datasheets and the company in the footer of the lists, where project.json ›
    letterhead says nothing. A project of before 0.15.86 keeps the 15P texts; a project made by openpnid new (title block base
    neutral) takes its own title block — the contacts in the header, the company in the footer — empty until they are written in
    Settings › Sheets and title block."""
    own = ((config or {}).get("drawings") or {}).get("title_block") or {}
    if own.get("base") != "neutral":
        return {"header": LETTERHEAD_15P[0], "footer": LETTERHEAD_15P[1], "company": "15P solutions"}
    tb = title_block(config)
    company = " ".join(x for x in (str(tb.get("company") or "").strip(), str(tb.get("company_2") or "").strip()) if x)
    contacts = " – ".join(c.strip() for c in tb.get("contacts") or [] if str(c).strip())
    return {"header": contacts, "footer": company, "company": company}


def languages() -> list[str]:
    """Languages the documents can be written in: English and those with a translation of the program."""
    found = {"en"}
    if I18N_DIR.is_dir():
        found |= {p.name for p in I18N_DIR.iterdir() if p.is_dir() and ((p / "LC_MESSAGES").is_dir() or (p / "catalog.json").exists())}
    return sorted(found)


# ---------------------------------------------------------------------------------------------------------------- reading
def title_block(config: dict) -> dict:
    """The title block of the project: the package's where the project sets nothing (a new project: an empty one)."""
    out = _base_title_block(config)
    own = ((config.get("drawings") or {}).get("title_block") or {})
    for k in TITLE_KEYS:
        if k in own and own[k] not in (None, ""):
            out[k] = list(own[k]) if k == "contacts" else str(own[k])
    out["contacts"] = (list(out["contacts"]) + ["", "", ""])[:3]
    return out


KEEP_VERSIONS = 20                                         # 0.15.33: dated versions of a drawing kept (drawing_history.KEEP)


def _history_keep(cfg: dict) -> int:
    from .drawing_history import keep_of
    return keep_of(cfg)


CAPS = ("hidden", "symbol")                              # 0.15.12: how the caps are drawn in the P&ID


def caps_drawn(config: dict) -> str:
    """0.15.12: 'hidden' (default: the cap is not drawn, its nozzle is marked closed) or 'symbol' (drawn, without a tag)."""
    v = str(((config.get("drawings") or {}).get("caps") or "hidden")).lower()
    return v if v in CAPS else "hidden"


FIRST_LAYOUTS = ("topology", "grid")


def first_layout(config: dict) -> str:
    """0.15.83 (point 68): how a page of the P&ID drawn for the first time is laid out — 'topology' (default: from how its objects are
    connected, as Reposition) or 'grid' (the rows of before)."""
    v = str(((config.get("drawings") or {}).get("first_layout") or "topology")).lower()
    return v if v in FIRST_LAYOUTS else "topology"


def sheet_format(config: dict) -> str:
    f = str(((config.get("drawings") or {}).get("sheet_format") or DEFAULT_FORMAT)).upper()
    return f if f in FORMATS else DEFAULT_FORMAT


def computer(user_cfg: dict | None = None) -> dict:
    from . import project as prj
    cfg = prj.user_config() if user_cfg is None else user_cfg
    from .updates import choice
    return {"drawio": cfg.get("drawio", ""), "update_check": choice(cfg), "drawio_export": "off" if str(cfg.get("drawio_export") or "on").lower() == "off" else "on",
            "issue_repo": cfg.get("issue_repo", "")}


def read(root: Path, piping: dict | None = None) -> dict:
    """Every setting with its value, by section (what the tab shows and the operation 'settings' returns)."""
    root = Path(root)
    cfg = json.loads((root / "project.json").read_text(encoding="utf-8"))
    p = cfg.get("project", {})
    tc = cfg.get("toolchain", {})
    if piping is None:
        from .db import ProjectDB
        path = root / tc.get("models", {}).get("piping", ProjectDB.DEFAULT_MODELS["piping"])
        try:
            piping = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            piping = {}
    from . import piping as pip
    from .drawio_export import find_exe
    return {
        "project": {"code": p.get("code", ""), "name": p.get("name", ""), "client": p.get("client", ""), "language": (p.get("language") or "en").lower(),
                    "start": p.get("start", ""), "revision": str(p.get("revision", "0") or "0"),
                    "goal": str(p.get("goal") or "complete"), "deliverables": list(p.get("deliverables") or []),
                    "nozzles": str(p.get("nozzles") or "named"), "colour": str(p.get("colour") or "auto")},
        "drawings": {"sheet_format": sheet_format(cfg), "caps": caps_drawn(cfg), "title_block": title_block(cfg), "history_keep": _history_keep(cfg),
                     "first_layout": first_layout(cfg),
                     "own": sorted(k for k in ((cfg.get("drawings") or {}).get("title_block") or {}) if k != "base"), "pid": _pid_look(cfg)},
        "lines": {"master_case": piping.get("master_case", ""), "line_name": piping.get("line_name") or pip.DEFAULT_NAME,
                  "line_label": piping.get("line_label") or "number"},
        "program": {"auto_snapshot": bool(tc.get("auto_snapshot", False)), "pipe_class_library": tc.get("pipe_class_library", ""),
                    "blueprints": list(tc.get("blueprints", []) or []), "parts": list(tc.get("parts", []) or []), "check": tc.get("check") if tc.get("check") in CHECK_WHEN else "on_request",
                    "roles_library": tc.get("roles_library", "")},
        "computer": {**computer(), "drawio_found": find_exe(cfg) or ""},
        "formats": list(FORMATS), "languages": languages(), "goals": _goals(root), "deliverables": _deliverables(root),
    }


def _pid_look(cfg: dict) -> dict:
    from .pid import look as lookm
    return lookm.look(cfg)


def _deliverables(root: Path) -> list[dict]:
    from . import workflow as wf
    from .i18n import ct
    try:
        return [{"id": d["id"], "title": ct("workflow", "deliv." + d["id"], d["title"]), "requires": list(d.get("requires", []))}
                for d in wf.load_catalog(root)["deliverables"]]
    except wf.CatalogError:
        return []


def _goals(root: Path) -> list[dict]:
    from . import workflow as wf
    try:
        return [{"id": g["id"], "title": g["title"], "text": g["text"], "deliverables": list(g.get("deliverables", []))} for g in wf.goals(root)]
    except wf.CatalogError:
        return [{"id": "complete", "title": _("Complete project"), "text": ""}]


# ---------------------------------------------------------------------------------------------------------------- writing
def apply(root: Path, values: dict, piping: dict | None, user: str = "", ai: bool = False, preview: bool = False) -> dict:
    """Changes settings. values: {section: {key: value}} with the sections of read(). project.json and the user's config.json
    are written here (a .bak of project.json is kept, a line goes to the audit); the line settings are changed in `piping` (the
    caller saves and loads it). Raises ValueError with a sentence for a person. Returns {changes: [...], piping: bool}."""
    root = Path(root)
    path = root / "project.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    before = json.dumps(cfg, sort_keys=True)
    changes: list[str] = []
    values = values or {}
    unknown = sorted(set(values) - {"project", "drawings", "lines", "program", "computer"})
    if unknown:
        raise ValueError(_("unknown section(s) of the settings: {names} — project, drawings, lines, program, computer").format(names=", ".join(unknown)))

    # --- project
    pv = values.get("project") or {}
    if "code" in pv and str(pv["code"]).strip() != cfg.get("project", {}).get("code"):
        raise ValueError(_("the project code cannot be changed: it is in the names of the files and in the drawing numbers"))
    for k, v in pv.items():
        if k == "code":
            continue
        if k not in PROJECT_KEYS:
            raise ValueError(_("unknown setting project.{key}").format(key=k))
        v = str(v if v is not None else "").strip()
        if k == "name" and not v:
            raise ValueError(_("the project needs a name"))
        if k == "language":
            v = v.lower() or "en"
            if v not in languages():
                raise ValueError(_("language '{lang}': the documents can be written in {langs}").format(lang=v, langs=", ".join(languages())))
        if k == "start" and v:
            try:
                if not DATE_RE.match(v):
                    raise ValueError
                date.fromisoformat(v)
            except ValueError:
                raise ValueError(_("start date '{date}': write it YYYY-MM-DD").format(date=v)) from None
        if k == "revision" and not v:
            v = "0"
        if k == "deliverables":                      # 0.14.9: the ticks of a goal of the project's own
            items = v if isinstance(v, list) else [x for x in str(pv[k] or "").replace(",", " ").split()]
            items = [str(x).strip() for x in (pv[k] if isinstance(pv[k], list) else items) if str(x).strip()]
            ids = [d["id"] for d in _deliverables(root)]
            bad = [x for x in items if x not in ids]
            if bad:
                raise ValueError(_("deliverable(s) unknown: {bad} — {list}").format(bad=", ".join(bad), list=", ".join(ids)))
            if items != list(cfg.get("project", {}).get("deliverables") or []):
                if items:
                    cfg.setdefault("project", {})["deliverables"] = items
                else:
                    cfg.setdefault("project", {}).pop("deliverables", None)
                changes.append(_("documents of the goal: {list}").format(list=", ".join(items) or _("(none)")))
            continue
        if k == "colour":                            # 0.16.63 (issue #32): the colour of the project in the dashboard
            from .webui.project_colour import PALETTE
            v = v or "auto"
            if v != "auto" and v not in PALETTE:
                raise ValueError(_("colour '{v}': auto or one of {list}").format(v=v, list=", ".join(PALETTE)))
            if v != str(cfg.get("project", {}).get("colour") or "auto"):
                if v == "auto":
                    cfg.setdefault("project", {}).pop("colour", None)
                else:
                    cfg.setdefault("project", {})["colour"] = v
                changes.append(_("colour of the project: {v}").format(v=v))
            continue
        if k == "nozzles":                           # 0.14.9: implicit | named | detailed
            v = v or "named"
            if v not in NOZZLE_DEPTHS:
                raise ValueError(_("nozzles '{v}': one of {list}").format(v=v, list=", ".join(NOZZLE_DEPTHS)))
            if v != str(cfg.get("project", {}).get("nozzles") or "named"):
                if v == "named":
                    cfg.setdefault("project", {}).pop("nozzles", None)
                else:
                    cfg.setdefault("project", {})["nozzles"] = v
                changes.append(_("nozzles: {v}").format(v=v))
            continue
        if k == "goal":                              # 0.14.7: one of the goals of the workflow catalog
            v = v or "complete"
            ids = [g["id"] for g in _goals(root)]
            if v not in ids:
                raise ValueError(_("goal '{goal}' unknown: {list}").format(goal=v, list=", ".join(ids)))
            if v != str(cfg.get("project", {}).get("goal") or "complete"):
                if v == "complete":
                    cfg.setdefault("project", {}).pop("goal", None)
                else:
                    cfg.setdefault("project", {})["goal"] = v
                changes.append(_("goal of the project: {goal}").format(goal=next(g["title"] for g in _goals(root) if g["id"] == v)))
            continue
        old = str(cfg.get("project", {}).get(k, "0" if k == "revision" else "") or ("0" if k == "revision" else ""))
        if v != old:
            if v or k in ("name", "revision"):
                cfg.setdefault("project", {})[k] = v
            else:
                cfg.setdefault("project", {}).pop(k, None)
            changes.append(_("project {key}: {value}").format(key=k, value=v or _("(empty)")))

    # --- drawings
    dv = values.get("drawings") or {}
    for k in dv:
        if k not in ("sheet_format", "caps", "title_block", "pid", "history_keep", "first_layout"):
            raise ValueError(_("unknown setting drawings.{key}").format(key=k))
    if "history_keep" in dv:                                  # 0.15.33: how many dated versions of a drawing are kept
        try:
            n = int(str(dv["history_keep"]).strip() or KEEP_VERSIONS)
        except ValueError:
            raise ValueError(_("versions kept '{value}': a whole number from 1 to 200").format(value=dv["history_keep"])) from None
        if not 1 <= n <= 200:
            raise ValueError(_("versions kept '{value}': a whole number from 1 to 200").format(value=dv["history_keep"]))
        if n != _history_keep(cfg):
            if n == KEEP_VERSIONS:
                cfg.setdefault("drawings", {}).pop("history_keep", None)
            else:
                cfg.setdefault("drawings", {})["history_keep"] = n
            changes.append(_("versions kept of every drawing: {n}").format(n=n))
    if "pid" in dv:                                           # 0.15.31: the look of the P&ID
        from .pid import look as lookm
        old = lookm.look(cfg)
        if dv["pid"] == "standard":
            new = lookm.defaults()
        else:
            new = lookm.validate(dv["pid"] if isinstance(dv["pid"], dict) else {})
        if new != old:
            keep = lookm.stored(new)
            if keep:
                cfg.setdefault("drawings", {})["pid"] = keep
            else:
                cfg.setdefault("drawings", {}).pop("pid", None)
            parts = []
            for k in lookm.CATEGORIES:
                if new["scale"][k] != old["scale"][k]:
                    parts.append(_("scale of {kind}: {value}").format(kind=k, value=f"{new['scale'][k]:g}"))
            for k in lookm.KINDS:
                if new["color"][k] != old["color"][k]:
                    parts.append(_("colour of {kind}: {value}").format(kind=k, value=new["color"][k]))
            for k in lookm.TEXTS:
                if new["text"][k] != old["text"][k]:
                    parts.append(_("texts {text}: {size} pt {color}").format(text=k, size=f"{new['text'][k]['size']:g}", color=new["text"][k]["color"]))
            changes.append(_("look of the P&ID: {list}").format(list="; ".join(parts)))
    if "first_layout" in dv:                                  # 0.15.83 (point 68)
        v = str(dv["first_layout"] or "").lower() or "topology"
        if v not in FIRST_LAYOUTS:
            raise ValueError(_("first layout '{value}' unknown: topology or grid").format(value=dv["first_layout"]))
        if v != first_layout(cfg):
            if v == "topology":
                cfg.setdefault("drawings", {}).pop("first_layout", None)
            else:
                cfg.setdefault("drawings", {})["first_layout"] = v
            changes.append(_("layout of a new page of the P&ID: {value}").format(value=v))
    if "caps" in dv:                                          # 0.15.12
        c = str(dv["caps"] or "").lower() or "hidden"
        if c not in CAPS:
            raise ValueError(_("caps '{value}' unknown: hidden or symbol").format(value=dv["caps"]))
        if c != caps_drawn(cfg):
            if c == "hidden":
                cfg.setdefault("drawings", {}).pop("caps", None)
            else:
                cfg.setdefault("drawings", {})["caps"] = c
            changes.append(_("caps in the P&ID: {value}").format(value=c))
    if "sheet_format" in dv:
        f = str(dv["sheet_format"] or "").upper() or DEFAULT_FORMAT
        if f not in FORMATS:
            raise ValueError(_("format '{format}' unknown: A4, A3, A2, A1 or A0").format(format=dv["sheet_format"]))
        if f != sheet_format(cfg):
            if f == DEFAULT_FORMAT:
                cfg.setdefault("drawings", {}).pop("sheet_format", None)
            else:
                cfg.setdefault("drawings", {})["sheet_format"] = f
            changes.append(_("new sheets of the P&ID: {format}").format(format=f))
    tb = {k: v for k, v in (dv.get("title_block") or {}).items() if k != "base"}
    pkg = _base_title_block(cfg)
    for k, v in tb.items():
        if k not in TITLE_KEYS:
            raise ValueError(_("unknown setting drawings.title_block.{key}").format(key=k))
        if k == "contacts":
            if isinstance(v, str):
                v = v.splitlines()
            v = [str(x).strip() for x in (v or [])]
            if len([x for x in v if x]) > 3:
                raise ValueError(_("the title block has room for three lines of contacts"))
            v = ([x for x in v if x] + ["", "", ""])[:3]
            same = v == (pkg["contacts"] + ["", "", ""])[:3]
        else:
            v = str(v or "").strip()
            same = v == pkg[k] or not v
        own = cfg.setdefault("drawings", {}).setdefault("title_block", {})
        now = title_block(cfg)[k]
        if (v if k == "contacts" else (v or pkg[k])) != now:
            changes.append(_("title block {key}: {value}").format(key=k, value=" / ".join(x for x in v if x) if k == "contacts" else (v or pkg[k])))
        if same:
            own.pop(k, None)
        else:
            own[k] = v
    if not (cfg.get("drawings") or {}).get("title_block"):
        (cfg.get("drawings") or {}).pop("title_block", None)
    if "drawings" in cfg and not cfg["drawings"]:
        cfg.pop("drawings")

    # --- program (this project)
    gv = values.get("program") or {}
    tc = cfg.setdefault("toolchain", {})
    for k, v in gv.items():
        if k not in PROGRAM_KEYS:
            raise ValueError(_("unknown setting program.{key}").format(key=k))
        if k == "check":                             # 0.15.49 (point 38)
            v = str(v or "").strip() or "on_request"
            if v not in CHECK_WHEN:
                raise ValueError(_("program.check is one of: {values}").format(values=", ".join(CHECK_WHEN)))
            if v != (tc.get("check") or "on_request"):
                if v == "on_request":
                    tc.pop("check", None)
                else:
                    tc["check"] = v
                changes.append(_("Check: {state}").format(state=_("also after every Load") if v == "after_load" else _("on request")))
            continue
        if k == "auto_snapshot":
            v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "on", "yes")
            if v != bool(tc.get("auto_snapshot", False)):
                tc["auto_snapshot"] = v
                changes.append(_("automatic snapshot before every Load: {state}").format(state=_("on") if v else _("off")))
        elif k in ("pipe_class_library", "roles_library"):          # 0.15.89 (point 52): the folder of the user's library of roles
            v = str(v or "").strip()
            if v and not Path(v).expanduser().is_dir():
                raise ValueError((_("pipe class library: the folder {path} does not exist") if k == "pipe_class_library"
                                  else _("roles library: the folder {path} does not exist")).format(path=v))
            if v != (tc.get(k) or ""):
                if v:
                    tc[k] = v
                else:
                    tc.pop(k, None)
                changes.append((_("pipe class library: {path}") if k == "pipe_class_library" else _("roles library: {path}")).format(path=v or _("(none)")))
        else:                                       # blueprints, parts (0.15.66): folders, one per line
            items = v.splitlines() if isinstance(v, str) else list(v or [])
            items = [str(x).strip() for x in items if str(x).strip()]
            for x in items:
                if not Path(x).expanduser().is_dir():
                    raise ValueError((_("blueprint library: the folder {path} does not exist") if k == "blueprints"
                                      else _("parts catalogs: the folder {path} does not exist")).format(path=x))
            if items != list(tc.get(k, []) or []):
                if items:
                    tc[k] = items
                else:
                    tc.pop(k, None)
                changes.append((_("blueprint libraries: {paths}") if k == "blueprints" else _("parts catalogs: {paths}")).format(paths=", ".join(items) or _("(none)")))

    # --- lines (piping model, in memory)
    lv = values.get("lines") or {}
    piping_changed = False
    if lv:
        if piping is None:
            raise ValueError(_("the settings of the lines need the piping model"))
        from . import piping as pip
        for k, v in lv.items():
            if k not in LINE_KEYS:
                raise ValueError(_("unknown setting lines.{key}").format(key=k))
            v = str(v or "").strip()
            if k == "line_label" and v not in ("", "number", "name"):
                raise ValueError(_("line_label must be 'number' or 'name'"))
            default = {"line_name": pip.DEFAULT_NAME, "line_label": "number", "master_case": ""}[k]
            if (v or default) != (piping.get(k) or default):
                if v and v != default:
                    piping[k] = v
                else:
                    piping.pop(k, None)
                piping_changed = True
                changes.append(_("lines {key}: {value}").format(key=k, value=v or default or _("(none)")))

    # --- this computer
    cv = values.get("computer") or {}
    from . import project as prj
    ucfg = prj.user_config()
    user_before = json.dumps(ucfg, sort_keys=True)
    for k, v in cv.items():
        if k not in COMPUTER_KEYS:
            raise ValueError(_("unknown setting computer.{key}").format(key=k))
        if ai:
            raise ValueError(_("the settings of this computer are changed by a person, in the dashboard"))
        v = str(v or "").strip()
        if k == "update_check":                      # 0.15.127 (point 83): ask | at_start | never
            from .updates import CHOICES, DEFAULT_CHOICE, choice, choice_label
            v = v or DEFAULT_CHOICE
            if v not in CHOICES:
                raise ValueError(_("update check '{v}': one of {list}").format(v=v, list=", ".join(CHOICES)))
            if v != choice(ucfg):
                if v == DEFAULT_CHOICE:
                    ucfg.pop("update_check", None)
                else:
                    ucfg["update_check"] = v
                changes.append(_("updates on this computer: {choice}").format(choice=choice_label(v)))
            continue
        if k == "issue_repo":                        # 0.16.59 (LISTA 92): where Report a problem sends directly (with gh signed in)
            if v and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", v):
                raise ValueError(_("repository for the reports '{v}': owner/name, e.g. openpnid/openpnid").format(v=v))
            if v != (ucfg.get("issue_repo") or ""):
                if v:
                    ucfg["issue_repo"] = v
                else:
                    ucfg.pop("issue_repo", None)
                changes.append(_("reports of problems sent to: {v}").format(v=v or _("the form of the public repository, in the browser")))
            continue
        if k == "drawio_export":                     # 0.16.39 (issue #9): on | off — off writes the drawings, never starts draw.io
            v = v or "on"
            if v not in ("on", "off"):
                raise ValueError(_("export of the drawings '{v}': on or off").format(v=v))
            was = "off" if str(ucfg.get("drawio_export") or "on").lower() == "off" else "on"
            if v != was:
                if v == "on":
                    ucfg.pop("drawio_export", None)
                else:
                    ucfg["drawio_export"] = "off"
                changes.append(_("export of the drawings on this computer: {v}").format(v=v))
            continue
        if v and not Path(v).expanduser().is_file():
            raise ValueError(_("draw.io: there is no file {path}").format(path=v))
        if v != (ucfg.get("drawio") or ""):
            if v:
                ucfg["drawio"] = v
            else:
                ucfg.pop("drawio", None)
            changes.append(_("draw.io on this computer: {path}").format(path=v or _("found by itself")))

    if preview:
        return {"changes": changes, "piping": piping_changed}
    if json.dumps(cfg, sort_keys=True) != before:
        shutil.copy2(path, path.with_suffix(".json.bak"))
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        _audit(root, user, "project.json", _("settings"))
    if json.dumps(ucfg, sort_keys=True) != user_before:
        prj.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        prj.CONFIG_FILE.write_text(json.dumps(ucfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"changes": changes, "piping": piping_changed}


def _audit(root: Path, user: str, file: str, what: str) -> None:
    try:
        f = root / "00_management" / "audit.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "user": user or "", "file": file, "what": what}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def sync_project_row(db) -> bool:
    """The project row of the database follows project.json (name, client, revision): the documents read it from there."""
    if not db.scalar("SELECT name FROM sqlite_master WHERE name = 'project'"):
        return False
    p = db.config.get("project", {})
    row = db.rows("SELECT name, client, revision FROM project WHERE id = 1")
    want = (p.get("name") or "", p.get("client") or "", str(p.get("revision") or "0"))
    if row and (row[0]["name"] or "", row[0]["client"] or "", row[0]["revision"] or "0") != want:
        db.con.execute("UPDATE project SET name = ?, client = ?, revision = ? WHERE id = 1", want)
        db.con.commit()
        return True
    return False
