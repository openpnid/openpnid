"""Help of the dashboard (0.10.12): Markdown chapters in openpnid/help/<lang>/NN-slug.md, rendered with a small
converter written for this purpose (standard library only), with search and context links (the "?" of every page).

Chapter format (see openpnid/help/README.md): front matter (title, summary, source), Markdown, and containers
`::: quick` (In 60 seconds), `::: detail`, `::: example`, `::: note`, `::: warning` closed by `:::`. The
"Quick / Full" switch of the help page hides detail and example containers.

Language: the UI language (P15_LANG); a chapter missing in that language is shown in English; a translation carries
`source: <hash>` of the English text it was made from, and is flagged when the English changed since.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path

from ..i18n import _, ui_lang

E = html.escape
HELP_DIR = Path(__file__).resolve().parent.parent / "help"
DEFAULT = "en"

CSS = """
.hlp{display:grid;grid-template-columns:230px minmax(0,1fr);gap:22px;align-items:start}
.hlp nav.toc{position:sticky;top:8px;background:#fff;border:1px solid #d6dee3;border-radius:6px;padding:10px 12px;max-height:92vh;overflow:auto;font-size:13px}
.hlp nav.toc a{display:block;text-decoration:none;padding:2px 4px;border-radius:3px}.hlp nav.toc a.on{background:#e8f4fb;font-weight:bold}
.hlp nav.toc .sub a{padding-left:16px;font-size:12px;color:#41515c}.hlp nav.toc h4{margin:10px 0 4px;font-size:11px;letter-spacing:.06em;color:#5a6a75;text-transform:uppercase}
.hlp article{background:#fff;border:1px solid #d6dee3;border-radius:6px;padding:6px 26px 22px;line-height:1.55;max-width:900px}
.hlp article h1{font-size:24px;margin:18px 0 6px}.hlp article h2{font-size:18px;margin:26px 0 6px;border-bottom:1px solid #e1e8ec;padding-bottom:3px}
.hlp article h3{font-size:15px;margin:18px 0 4px;color:#17222a}.hlp article h4{font-size:14px;margin:14px 0 2px}
.hlp article code{font-family:Liberation Mono,monospace;font-size:12.5px;background:#eef3f6;border-radius:3px;padding:0 4px}
.hlp article pre{background:#17222a;color:#e3eaee;padding:10px 12px;border-radius:5px;overflow:auto;line-height:1.4}.hlp article pre code{background:none;color:inherit;padding:0}
.hlp article table{margin:8px 0}.hlp article blockquote{margin:8px 0;padding:2px 12px;border-left:3px solid #b9c7d0;color:#41515c}
.hb{border-radius:6px;padding:8px 14px;margin:12px 0;border:1px solid var(--hc);border-left:5px solid var(--hc);background:var(--hb)}
.hb .hb-t{font-size:11px;font-weight:bold;letter-spacing:.07em;text-transform:uppercase;color:var(--hc);margin-bottom:2px}
.hb-quick{--hc:#18a303;--hb:#f1faef}.hb-detail{--hc:#0369a3;--hb:#f3f9fd}.hb-example{--hc:#a33e03;--hb:#fdf6f0}.hb-note{--hc:#5a6a75;--hb:#f6f8f9}.hb-warning{--hc:#c0392b;--hb:#fdf1ef}
body.hq .hb-detail,body.hq .hb-example{display:none}
.hbar{display:flex;gap:10px;align-items:center;margin:0 0 12px;flex-wrap:wrap}.hbar form{display:flex;gap:6px}.hbar input[type=text]{width:300px}
.hbar .seg a{display:inline-block;padding:4px 12px;border:1px solid #0369a3;color:#0369a3;text-decoration:none;font-size:13px;cursor:pointer}
.hbar .seg a:first-child{border-radius:4px 0 0 4px}.hbar .seg a:last-child{border-radius:0 4px 4px 0;border-left:0}
.hbar .seg a.on{background:#0369a3;color:#fff}
.hlp .stale{background:#fff3e6;border:1px solid #a33e03;border-radius:4px;padding:4px 10px;margin:8px 0;font-size:12px}
.hlp .hits li{margin:8px 0}.hlp .hits .sn{color:#41515c;font-size:13px}
.hlp .cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px}.hlp .cards a{display:block;background:#fff;border:1px solid #d6dee3;border-radius:6px;padding:10px 12px;text-decoration:none;color:#17222a}
.hlp .cards a:hover{border-color:#0369a3}.hlp .cards b{color:#0369a3}.hlp .cards span{display:block;font-size:12px;color:#5a6a75}
a.helpq{display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;border:1px solid #fff;border-radius:50%;font-size:13px}
"""

JS = """<script>
(function(){var b=document.body,k='p15help';
 function set(m){b.classList.toggle('hq',m=='quick');document.querySelectorAll('.hbar .seg a').forEach(function(a){a.classList.toggle('on',a.dataset.m==m)});
  try{localStorage.setItem(k,m)}catch(e){}}
 var m='full';try{m=localStorage.getItem(k)||'full'}catch(e){}
 document.querySelectorAll('.hbar .seg a').forEach(function(a){a.onclick=function(){set(a.dataset.m)}});set(m);
 if(location.hash){var t=document.getElementById(location.hash.slice(1));if(t)t.scrollIntoView();}})();
</script>"""

LABELS = {"quick": lambda: _("In 60 seconds"), "detail": lambda: _("Details"), "example": lambda: _("Worked example"),
          "note": lambda: _("Note"), "warning": lambda: _("Careful")}

# --------------------------------------------------------------------------- files


def _read(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    meta = {}
    if raw.startswith("---\n"):
        end = raw.find("\n---", 4)
        if end > 0:
            for line in raw[4:end].splitlines():
                k, _sep, v = line.partition(":")
                if _sep:
                    meta[k.strip()] = v.strip()
            raw = raw[end + 4:].lstrip("\n")
    return meta, raw


def source_hash(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:10]


def chapters(lang: str | None = None) -> list[dict]:
    """[{slug, title, summary, order, path, lang, stale, group}] in order; the English file defines the list."""
    lang = lang or ui_lang()
    out = []
    from .. import parts_costing                    # 0.15.69: the chapters of OpenPnID Corporate, when it is installed
    from .. import plugins                          # 0.15.125: and the chapters of the active plugins
    extra = [f for d in parts_costing.help_dirs() + plugins.help_dirs() for f in sorted(d.glob("*.md"))]
    for f in sorted((HELP_DIR / DEFAULT).glob("*.md")) + extra:
        m = re.match(r"(\d+)-(.+)\.md$", f.name)
        if not m:
            continue
        meta_en, body_en = _read(f)
        path, used, stale = f, DEFAULT, False
        meta = meta_en
        if lang != DEFAULT and (HELP_DIR / lang / f.name).is_file():
            meta_t, _body = _read(HELP_DIR / lang / f.name)
            path, used, meta = HELP_DIR / lang / f.name, lang, meta_t
            stale = meta_t.get("source", "") != source_hash(body_en)
        out.append({"slug": m[2], "order": int(m[1]), "title": meta.get("title") or meta_en.get("title") or m[2],
                    "summary": meta.get("summary") or meta_en.get("summary", ""), "path": path, "lang": used, "stale": stale,
                    "group": meta_en.get("group", "")})
    return out


def help_map() -> list:
    f = HELP_DIR / "help_map.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def help_url(path: str) -> str:
    """Context help of a dashboard page: the first rule of help_map.json whose regex matches the path."""
    for rule in help_map():
        if re.fullmatch(rule[0], path):
            return "/help/" + rule[1]
    return "/help"


# --------------------------------------------------------------------------- Markdown -> HTML


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", re.sub(r"<[^>]+>|`", "", text).lower()).strip("-")
    return s or "section"


def _inline(text: str) -> str:
    codes = []

    def keep(m):
        codes.append(f"<code>{E(m[1])}</code>")
        return f"\x00{len(codes) - 1}\x00"
    t = re.sub(r"`([^`]+)`", keep, text)
    t = E(t, quote=False)

    def link(m):
        label, url = m[1], html.unescape(m[2])
        if url.startswith("help:"):
            url = "/help/" + url[5:]
        elif url.startswith("page:"):
            url = url[5:]
        ext = " target='_blank' rel='noopener'" if url.startswith("http") else ""
        return f"<a href='{E(url)}'{ext}>{label}</a>"
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m[1])], t)
    return t


class _Doc:
    def __init__(self):
        self.heads = []          # (level, id, text)
        self.ids = set()

    def hid(self, text: str) -> str:
        base = slug(text)
        i, n = base, 2
        while i in self.ids:
            i, n = f"{base}-{n}", n + 1
        self.ids.add(i)
        return i


def _split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _list(lines: list[str], i: int, doc: _Doc) -> tuple[str, int]:
    """Nested list starting at lines[i] (bullet or number); items continue on indented lines."""
    def item_re(s):
        return re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", s)
    first = item_re(lines[i])
    base = len(first[1])
    tag = "ol" if first[2][0].isdigit() else "ul"
    out = [f"<{tag}>"]
    while i < len(lines):
        m = item_re(lines[i])
        if not m or len(m[1]) < base:
            break
        if len(m[1]) > base:        # deeper item without a parent item: treat as nested of the previous
            sub, i = _list(lines, i, doc)
            out.append(sub)
            continue
        text = [m[3]]
        i += 1
        nested = ""
        while i < len(lines):
            if not lines[i].strip():
                if i + 1 < len(lines) and re.match(r"^\s{2,}\S", lines[i + 1]) and not item_re(lines[i + 1]):
                    text.append("")
                    i += 1
                    continue
                break
            m2 = item_re(lines[i])
            if m2 and len(m2[1]) > base:
                nested, i = _list(lines, i, doc)
                continue
            if m2 and len(m2[1]) <= base:
                break
            if re.match(r"^\s+\S", lines[i]):
                text.append(lines[i].strip())
                i += 1
                continue
            break
        body = _inline(" ".join(t for t in text if t))
        out.append(f"<li>{body}{nested}</li>")
    out.append(f"</{tag}>")
    return "".join(out), i


def _blocks(lines: list[str], doc: _Doc) -> str:
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^:::\s*(\w+)\s*$", line)
        if m:                                    # container, nesting counted by the opening markers
            depth, j = 1, i + 1
            while j < len(lines) and depth:
                if re.match(r"^:::\s*\w+\s*$", lines[j]):
                    depth += 1
                elif lines[j].strip() == ":::":
                    depth -= 1
                j += 1
            inner = lines[i + 1:j - 1] if depth == 0 else lines[i + 1:j]
            kind = m[1] if m[1] in LABELS else "note"
            out.append(f"<div class='hb hb-{kind}'><div class='hb-t'>{E(LABELS[kind]())}</div>{_blocks(inner, doc)}</div>")
            i = j
            continue
        m = re.match(r"^(```+)\s*(\w*)\s*$", line)
        if m:
            j = i + 1
            while j < len(lines) and not lines[j].startswith(m[1]):
                j += 1
            out.append("<pre><code>" + E("\n".join(lines[i + 1:j]), quote=False) + "</code></pre>")
            i = j + 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*?)\s*#*$", line)
        if m:
            lvl, text = len(m[1]), m[2]
            hid = doc.hid(text)
            doc.heads.append((lvl, hid, re.sub(r"[`*]", "", text)))
            out.append(f"<h{lvl} id='{hid}'>{_inline(text)}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,})\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            head = _split_row(line)
            j = i + 2
            rows = []
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append(_split_row(lines[j]))
                j += 1
            th = "".join(f"<th>{_inline(c)}</th>" for c in head)
            body = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f"<div class='wrap'><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>")
            i = j
            continue
        if re.match(r"^\s*([-*]|\d+\.)\s+", line):
            h, i = _list(lines, i, doc)
            out.append(h)
            continue
        if line.startswith(">"):
            j = i
            q = []
            while j < len(lines) and lines[j].startswith(">"):
                q.append(lines[j].lstrip(">").strip())
                j += 1
            out.append(f"<blockquote>{_inline(' '.join(q))}</blockquote>")
            i = j
            continue
        j = i
        para = []
        while j < len(lines) and lines[j].strip() and not re.match(r"^(#{1,4}\s|```|:::|\s*([-*]|\d+\.)\s+|\||>)", lines[j]):
            para.append(lines[j].strip())
            j += 1
        if j == i:                                # a line no rule took: avoid looping
            para, j = [line.strip()], i + 1
        out.append(f"<p>{_inline(' '.join(para))}</p>")
        i = j
    return "".join(out)


def render(md: str) -> tuple[str, list]:
    doc = _Doc()
    h = _blocks(md.splitlines(), doc)
    return h, doc.heads


# --------------------------------------------------------------------------- pages


def _plain(md: str) -> str:
    t = re.sub(r"^:::.*$", "", md, flags=re.M)
    t = re.sub(r"```.*?```", lambda m: m[0].strip("`"), t, flags=re.S)
    return re.sub(r"[*`|]|\[([^\]]+)\]\([^)]*\)", lambda m: m[1] or " ", t)


def search(q: str, lang: str | None = None, limit: int = 30) -> list[dict]:
    terms = [t for t in re.split(r"\s+", q.lower().strip()) if t]
    if not terms:
        return []
    hits = []
    for ch in chapters(lang):
        _meta, body = _read(ch["path"])
        doc = _Doc()
        _blocks(body.splitlines(), doc)                 # to get the same heading ids as the page
        ids = iter(doc.heads)
        cur = (ch["title"], "")
        sections = [(cur, [])]
        for line in body.splitlines():
            if re.match(r"^#{1,4}\s", line):
                _lvl, hid, text = next(ids, (0, "", line))
                cur = (text, hid)
                sections.append((cur, []))
            else:
                sections[-1][1].append(line)
        for (title, hid), lines in sections:
            text = _plain("\n".join(lines))
            low = (title + " " + text).lower()
            if not all(t in low for t in terms):
                continue
            score = sum(low.count(t) for t in terms) + (5 if all(t in title.lower() for t in terms) else 0)
            pos = low.find(terms[0], len(title))
            snip = text[max(0, pos - 70 - 0):pos + 140].replace("\n", " ").strip() if pos >= 0 else text[:140]
            hits.append({"score": score, "chapter": ch["title"], "slug": ch["slug"], "title": title, "id": hid, "snip": snip})
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]


def _bar(q: str = "", with_toggle: bool = True) -> str:
    seg = (f"<span class='seg'><a data-m='quick' title='{E(_('only the In 60 seconds boxes and the text between: details and examples hidden'))}'>{E(_('Quick'))}</a>"
           f"<a data-m='full'>{E(_('Full'))}</a></span>") if with_toggle else ""
    return (f"<div class='hbar'><form method='get' action='/help'><input type='text' name='q' value='{E(q)}' placeholder='{E(_('search the help…'))}'> "
            f"<button class='btn'>{E(_('Search'))}</button></form>{seg}</div>")


def _toc(chs: list[dict], cur: str | None, heads: list | None = None) -> str:
    out = ["<nav class='toc'>", f"<a href='/help' class='{'on' if cur is None else ''}'>{E(_('Contents'))}</a>"]
    group = None
    for ch in chs:
        if ch["group"] != group:
            group = ch["group"]
            if group:
                out.append(f"<h4>{E(group)}</h4>")
        out.append(f"<a href='/help/{ch['slug']}' class='{'on' if ch['slug'] == cur else ''}'>{E(ch['title'])}</a>")
        if ch["slug"] == cur and heads:
            out.append("<div class='sub'>" + "".join(f"<a href='#{hid}'>{E(t)}</a>" for lvl, hid, t in heads if lvl == 2) + "</div>")
    out.append("</nav>")
    return "".join(out)


def index_page(q: str = "") -> tuple[str, str]:
    chs = chapters()
    if q:
        hits = search(q)
        li = "".join(f"<li><a href='/help/{h['slug']}#{h['id']}'><b>{E(h['title'])}</b></a> <span class='k'>{E(h['chapter'])}</span>"
                     f"<div class='sn'>…{E(h['snip'])}…</div></li>" for h in hits)
        body = f"<h2>{E(_('Search: {q}').format(q=q))}</h2>" + (f"<ul class='hits'>{li}</ul>" if hits else f"<p>{E(_('Nothing found.'))}</p>")
    else:
        body = (f"<p>{E(_('One help, in layers: every chapter starts with an In 60 seconds box; the rest is for when you need it. Quick hides details and examples.'))}</p>"
                "<div class='cards'>" + "".join(
                    f"<a href='/help/{c['slug']}'><b>{E(c['title'])}</b><span>{E(c['summary'])}</span></a>" for c in chs) + "</div>")
    return (f"<div class='hlp'>{_toc(chs, None)}<div>{_bar(q)}{body}</div></div>{JS}", _("Help"))


def chapter_page(slug_: str) -> tuple[str, str] | None:
    chs = chapters()
    ch = next((c for c in chs if c["slug"] == slug_), None)
    if ch is None:
        return None
    _meta, body = _read(ch["path"])
    h, heads = render(body)
    notes = ""
    if ch["lang"] != ui_lang() and ui_lang() != DEFAULT:
        notes = f"<div class='stale'>{E(_('Not translated yet: shown in English.'))}</div>"
    elif ch["stale"]:
        notes = f"<div class='stale'>{E(_('The English text changed after this translation was made.'))}</div>"
    i = chs.index(ch)
    prev = f"<a href='/help/{chs[i - 1]['slug']}'>&larr; {E(chs[i - 1]['title'])}</a>" if i else "<span></span>"
    nxt = f"<a href='/help/{chs[i + 1]['slug']}'>{E(chs[i + 1]['title'])} &rarr;</a>" if i + 1 < len(chs) else ""
    pn = f"<p style='display:flex;justify-content:space-between;margin-top:22px'>{prev}{nxt}</p>"
    return (f"<div class='hlp'>{_toc(chs, slug_, heads)}<div>{_bar()}{notes}<article>{h}{pn}</article></div></div>{JS}", ch["title"])
