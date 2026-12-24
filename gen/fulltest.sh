#!/bin/bash
# The whole check before a delivery (developer tool, Linux/macOS): unit tests on Python 3.13 and 3.11 with TMPDIR behind a
# symbolic link, and every text/catalog/library check of the delivery rules.
#   bash gen/fulltest.sh 313      tests on python3.13 (TMPDIR=/tmp/link313)
#   bash gen/fulltest.sh 311      tests on python3.11 (TMPDIR=/tmp/link311)
#   bash gen/fulltest.sh checks   texts, help, AI guide, drawing library, stencils, symprev.js, compileall 3.11
#   bash gen/fulltest.sh          all three in a row (313 and 311 can also run in parallel, about 8 minutes each)
# Failures are listed by name (the lines FAIL:/ERROR:), then the summary.
cd "$(dirname "$0")/.." || exit 1
run() {
  local v=$1 py=$2
  mkdir -p "/tmp/real$v"; rm -rf "/tmp/real$v"/*; ln -sfn "/tmp/real$v" "/tmp/link$v"
  TMPDIR="/tmp/link$v" PYTHONIOENCODING=utf-8 "$py" -m unittest discover tests > "/tmp/test$v.log" 2>&1
  grep -a -E "^(FAIL|ERROR):" "/tmp/test$v.log"
  tail -4 "/tmp/test$v.log"
  if [ -f corporate/test.sh ]; then echo "corporate:"; bash corporate/test.sh "$v"; fi     # 0.15.69: the corporate package, when it is here
}
checks() {
  set -e
  python3 gen/extract_strings.py
  python3 gen/extract_strings.py --lint
  python3 gen/extract_catalog_texts.py
  python3 gen/make_help_reference.py
  python3 gen/make_help_reference.py --check
  python3 gen/help_status.py --check > /dev/null
  python3 gen/make_ai_guide.py --check
  python3 gen/make_model_schemas.py --check      # 0.15.134: docs/schemas from the forms
  python3 gen/make_check_codes.py --check        # 0.16.5: every text of the Check has its code
  if [ -f gen/make_release_notes.py ]; then python3 gen/make_release_notes.py --check; fi      # 0.15.128: the notes for the user (private repository)
  python3 gen/vendor_mxgraph.py --check
  python3 gen/make_stencils.py --check
  node --check openpnid/webui/static/symprev.js
  node --check openpnid/webui/static/chooser.js
  node --check openpnid/webui/static/suggest.js
  node --check openpnid/webui/static/lineends.js
  node --check openpnid/webui/static/tables.js
  node --check openpnid/webui/static/drawingtab.js
  node --check openpnid/webui/static/dirty.js
  node --check openpnid/webui/static/assistant.js
  python3.11 -m compileall -q openpnid gen tests > /tmp/compileall311.txt || { cat /tmp/compileall311.txt; echo "compileall 3.11 FAILED"; exit 1; }
  echo "compileall 3.11 OK"
  git status --short
  echo "CHECKS OK"
}
case "$1" in
  313) run 313 python3.13 ;;
  311) run 311 python3.11 ;;
  checks) checks ;;
  *) run 313 python3.13; run 311 python3.11; checks ;;
esac
