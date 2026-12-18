"""The drawing library inside the dashboard: mxGraph 4.2.2 (0.15.18, in place of the viewer of draw.io of 0.15.16). The preview
of an item in its form and the pictures of the box Symbol are drawn by the browser with it — offline, nothing is fetched from the
network. Our symbols are stencils of our own (openpnid/pid/stencils): no stencil library of anybody else is needed.

    python3 gen/vendor_mxgraph.py /path/to/mxgraph-4.2.2.tgz     copies the files into openpnid/webui/static/mxgraph/
    python3 gen/vendor_mxgraph.py --check                        exit 1 if a file differs from the hash in PROVENANCE.md

The package: `npm pack mxgraph@4.2.2` (https://registry.npmjs.org/mxgraph/-/mxgraph-4.2.2.tgz). Files:
  mxClient.min.js   javascript/mxClient.min.js of the package, unchanged (0.8 MB: the whole of mxGraph);
  LICENSE           the Apache License 2.0 of the package;
  PROVENANCE.md     where they come from: package, version, hashes of the package and of the files, the licence.
mxGraph 4.2.2 is the last release of jgraph/mxgraph (archived by its authors in 2020); draw.io carries on its own copy of it.
gen/compare_own_engines.py checks that it draws our symbols as the draw.io exporter does.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tarfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "openpnid" / "webui" / "static" / "mxgraph"
FILES = ("mxClient.min.js", "LICENSE")
MEMBERS = {"mxClient.min.js": "package/javascript/mxClient.min.js", "LICENSE": "package/LICENSE"}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def vendor(tgz: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz, "r:gz") as tar:
        names = set(tar.getnames())
        for need in list(MEMBERS.values()) + ["package/package.json"]:
            if need not in names:
                raise SystemExit(f"{tgz}: {need} missing — not the npm package of mxgraph?")
        pkg = json.loads(tar.extractfile("package/package.json").read().decode("utf-8"))
        for f, member in MEMBERS.items():
            (OUT / f).write_bytes(tar.extractfile(member).read())
    data = tgz.read_bytes()
    lines = [
        "# mxGraph drawing library — provenance",
        "",
        "Written by `gen/vendor_mxgraph.py`; do not edit the files of this folder by hand: run the script again on the package.",
        "",
        "| | |",
        "|---|---|",
        f"| Package | npm `{pkg.get('name')}` {pkg.get('version')} — https://registry.npmjs.org/mxgraph/-/mxgraph-{pkg.get('version')}.tgz |",
        f"| Source | {pkg.get('homepage', 'https://github.com/jgraph/mxgraph')} |",
        f"| Package SHA-1 (npm shasum) | `{hashlib.sha1(data).hexdigest()}` |",
        f"| Package SHA-256 | `{hashlib.sha256(data).hexdigest()}` |",
        f"| Copied on | {date.today().isoformat()} |",
        f"| Licence | {pkg.get('license')} — Apache License 2.0 (`LICENSE` of this folder), copyright JGraph Ltd |",
        "",
        "| File | What | SHA-256 |",
        "|---|---|---|",
        f"| `mxClient.min.js` | `javascript/mxClient.min.js` of the package, unchanged | `{sha256(OUT / 'mxClient.min.js')}` |",
        f"| `LICENSE` | `LICENSE` of the package | `{sha256(OUT / 'LICENSE')}` |",
        "",
        "Nothing is changed. No stencil library comes with it: the symbols of the P&ID are OpenPnID's own stencils",
        "(`openpnid/pid/stencils`), served by the dashboard as `/static/symbol-stencils.js` and registered by `static/symprev.js`.",
        "",
        "The dashboard loads these files from itself (`/static/mxgraph/…`) with `mxLoadResources` and `mxLoadStylesheets` off:",
        "no request leaves the computer.",
        "",
    ]
    (OUT / "PROVENANCE.md").write_text("\n".join(lines), encoding="utf-8")
    total = sum((OUT / f).stat().st_size for f in FILES)
    print(f"written: {OUT.relative_to(REPO).as_posix()} — mxGraph {pkg.get('version')}, {total / 1e6:.2f} MB")


def check() -> int:
    prov = OUT / "PROVENANCE.md"
    if not prov.is_file():
        print("no PROVENANCE.md: the drawing library is not in the program (the dashboard falls back on draw.io)")
        return 0
    text = prov.read_text(encoding="utf-8")
    bad = []
    for f in FILES:
        m = re.search(r"\| `%s` \|[^|]*\| `([0-9a-f]{64})` \|" % re.escape(f), text)
        if not m or not (OUT / f).is_file() or sha256(OUT / f) != m[1]:
            bad.append(f)
    for f in bad:
        print(f"{f}: differs from PROVENANCE.md (or missing)")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        sys.exit(check())
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    vendor(Path(sys.argv[1]))
