# Third-party software

OpenPnID has no Python dependencies outside the standard library. One library of somebody else is shipped inside it:

| What | Where | Version | Licence | Copyright |
|---|---|---|---|---|
| mxGraph (draws the previews of the symbols in the dashboard) | `openpnid/webui/static/mxgraph/` | 4.2.2, unchanged | Apache License 2.0 — [LICENSE](openpnid/webui/static/mxgraph/LICENSE) | JGraph Ltd |

Where it comes from and the hashes of its files: [PROVENANCE.md](openpnid/webui/static/mxgraph/PROVENANCE.md).

## Names of CFIHOS

The export as tables of CFIHOS 2.0 (`openpnid/cfihos_export.py`, `openpnid/cfihos_map.json`) uses only the **names** of tables, columns,
tag classes and properties of CFIHOS, the specification of IOGP (JIP36). No code, definition, picklist or file of the CFIHOS reference
data library is in this repository: it is published by IOGP under its own terms (All Rights Reserved), and a test fails if a CFIHOS code
appears. CFIHOS is a name of IOGP; OpenPnID is not endorsed by it, and the export is not certified.

## Texts adapted from AI-PID-Generator

Several design rules of the standard (`openpnid/design_rules.json`, the rules whose `source` names *AI-PID-Generator*) are adapted
from the engineering practices of **AI-PID-Generator** by Scott Duncan (https://github.com/ScottDuncanAI/AI-PID-Generator, version
`758c26c`), under the MIT licence. The texts are rewritten for OpenPnID; each rule says which original rule it comes from.

```
MIT License

Copyright (c) 2026 Scott Duncan

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Programs that OpenPnID works with but does not ship: **draw.io** (diagrams.net) for the drawings, **FreeCAD** for the 3D,
**LibreOffice** to open the lists. Each has its own licence.
