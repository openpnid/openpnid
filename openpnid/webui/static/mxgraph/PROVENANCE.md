# mxGraph drawing library — provenance

Written by `gen/vendor_mxgraph.py`; do not edit the files of this folder by hand: run the script again on the package.

| | |
|---|---|
| Package | npm `mxgraph` 4.2.2 — https://registry.npmjs.org/mxgraph/-/mxgraph-4.2.2.tgz |
| Source | https://github.com/jgraph/mxgraph |
| Package SHA-1 (npm shasum) | `52336443f10ab1039be79cc3fdd2eb8c00c91ba2` |
| Package SHA-256 | `6e71a8e000649b86cdcedaffbbbfaa446ec1bd8500f2afb278fcd54eb1ed73f5` |
| Copied on | 2026-12-02 |
| Licence | Apache-2.0 — Apache License 2.0 (`LICENSE` of this folder), copyright JGraph Ltd |

| File | What | SHA-256 |
|---|---|---|
| `mxClient.min.js` | `javascript/mxClient.min.js` of the package, unchanged | `776997760826fa8352f3935ebe5a7be90337bc33972861530f160f47948ea43f` |
| `LICENSE` | `LICENSE` of the package | `b40930bbcf80744c86c46a12bc9da056641d722716c378f5659b9e555ef833e1` |

Nothing is changed. No stencil library comes with it: the symbols of the P&ID are OpenPnID's own stencils
(`openpnid/pid/stencils`), served by the dashboard as `/static/symbol-stencils.js` and registered by `static/symprev.js`.

The dashboard loads these files from itself (`/static/mxgraph/…`) with `mxLoadResources` and `mxLoadStylesheets` off:
no request leaves the computer.
