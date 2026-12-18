"""Program texts -> i18n/openpnid.pot (gettext template), plus a lint of texts that escaped the i18n discipline.

    python3 gen/extract_strings.py            writes openpnid/i18n/openpnid.pot
    python3 gen/extract_strings.py --lint     lists user-facing texts NOT wrapped in _() / N_() / _d()

Extraction: every string literal passed to _( ), N_( ), _d( ) in openpnid/**/*.py (AST, so f-strings are refused:
a translatable text must be a plain literal with {placeholders} filled by .format()).
Lint (heuristic; a line with the comment "i18n: skip" is ignored): f-strings and plain literals with at least three words given to print(), the exceptions
(ValueError, KeyError), the message lists (issues/warnings/errors/out .append) and sys.exit() — the places
where the user reads what the program says. Internal names, SQL, HTML attributes and paths are ignored
as far as the heuristic can tell. Standard library only.
A translator starts from the .pot: msginit -l it -i openpnid.pot -o i18n/it/LC_MESSAGES/openpnid.po,
then msgfmt openpnid.po -o openpnid.mo (gettext tools) — or Poedit.
"""

import argparse
import ast
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "openpnid"
OUT = PKG / "i18n" / "openpnid.pot"
MARKERS = {"_", "N_", "_d"}
SINKS = {"print", "ValueError", "KeyError", "RuntimeError", "exit", "die"}
LIST_SINKS = {"issues", "warnings", "errors", "out", "lines", "rows", "msgs"}


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


SQL_START = ("SELECT", "INSERT", "UPDATE", "DELETE", "PRAGMA", "CREATE", "DROP", "WITH", "ON CONFLICT")


def words(text: str) -> int:
    if text.lstrip().upper().startswith(SQL_START):
        return 0
    text = re.sub(r"<[^>]+>|\{[^}]*\}|%\w|\b[a-z_]+='[^']*'", " ", text)        # tags, placeholders, HTML attributes
    return len(re.findall(r"[A-Za-z]{2,}", text))


def extract(files):
    entries, errors = {}, []
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        rel = f.relative_to(ROOT)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS and node.args:
                txt = literal(node.args[0])
                if txt is None:
                    if isinstance(node.args[0], (ast.Name, ast.Attribute)) and node.func.id == "_":
                        continue        # _(CONSTANT): the text was marked where the constant is defined with N_("...")
                    errors.append(f"{rel}:{node.lineno}: {node.func.id}() needs a plain string literal (no f-string, no concatenation)")
                    continue
                entries.setdefault(txt, []).append(f"{rel}:{node.lineno}")
    return entries, errors


SRC_LINES: dict[str, dict[int, str]] = {}


def lint(files):
    hits = []
    for f in files:
        src = f.read_text(encoding="utf-8")
        SRC_LINES[str(f.relative_to(ROOT))] = {i + 1: ln for i, ln in enumerate(src.splitlines())}
        tree = ast.parse(src, filename=str(f))
        rel = f.relative_to(ROOT)
        marked = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS:
                for sub in ast.walk(node):
                    marked.add(id(sub))
        webui = "webui" in f.parts
        for node in ast.walk(tree):
            if webui and isinstance(node, ast.Return) and node.value is not None:   # dashboard: every returned HTML is user-facing
                arg, name = node.value, "return"
            elif isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                is_sink = name in SINKS or (name == "append" and isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in LIST_SINKS) \
                    or (webui and name in ("send_html", "page")) or name == "add"
                if not is_sink or not node.args:
                    continue
                arg = node.args[0]
            else:
                continue
            cands = list(arg.elts) if isinstance(arg, ast.Tuple) else [arg]
            if isinstance(arg, ast.List):
                cands = [e.elts[0] if isinstance(e, ast.Tuple) and e.elts else e for e in arg.elts]
            for arg in cands:
                _lint_one(arg, marked, rel, node, name, hits)
    return hits


def _lint_one(arg, marked, rel, node, name, hits):
            if id(arg) in marked:
                return
            if isinstance(arg, ast.JoinedStr):
                txt = "".join(v.value for v in arg.values if isinstance(v, ast.Constant))
                kind = "f-string"
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                txt, kind = arg.value, "literal"
            elif isinstance(arg, ast.BinOp):      # concatenation: a hit only when an UNMARKED piece carries words
                txt, kind = "", "concatenation"
                def leaves(n):
                    if isinstance(n, ast.BinOp):
                        yield from leaves(n.left); yield from leaves(n.right)
                    else:
                        yield n
                for leaf in leaves(arg):
                    if id(leaf) in marked:
                        continue
                    if isinstance(leaf, ast.JoinedStr):
                        txt += "".join(v.value for v in leaf.values if isinstance(v, ast.Constant))
                    elif isinstance(leaf, ast.Constant) and isinstance(leaf.value, str):
                        txt += leaf.value
            else:
                return
            if words(txt) >= 3 and "i18n: skip" not in SRC_LINES.get(str(rel), {}).get(node.lineno, ""):
                hits.append(f"{rel}:{node.lineno}: {kind} in {name}(): {txt.strip()[:70]!r}")


def write_pot(entries) -> Path:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = ['msgid ""', 'msgstr ""', '"Project-Id-Version: openpnid\\n"', f'"POT-Creation-Date: {date.today().isoformat()}\\n"',
             '"MIME-Version: 1.0\\n"', '"Content-Type: text/plain; charset=UTF-8\\n"', '"Content-Transfer-Encoding: 8bit\\n"', ""]
    for txt in sorted(entries):
        lines.append("#: " + " ".join(entries[txt]))
        if "{" in txt:
            lines.append("#, python-brace-format")
        esc = txt.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        lines.append(f'msgid "{esc}"')
        lines.append('msgstr ""')
        lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    return OUT


def main():
    ap = argparse.ArgumentParser(description="program texts -> .pot / lint")
    ap.add_argument("--lint", action="store_true")
    a = ap.parse_args()
    files = sorted(p for p in PKG.rglob("*.py") if "i18n" not in p.parts or p.name == "i18n.py")
    if a.lint:
        hits = lint(files)
        print("\n".join(hits) if hits else "No unmarked user-facing text found (heuristic)")
        sys.exit(1 if hits else 0)
    entries, errors = extract(files)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    out = write_pot(entries)
    print(f"Written: {out.relative_to(ROOT)} — {len(entries)} texts from {len(files)} files")


if __name__ == "__main__":
    main()
