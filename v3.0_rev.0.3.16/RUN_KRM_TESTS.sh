#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$ROOT/KRM/Backend"
TMP="$BACKEND/.krm-browser-interoperability.krmi"
trap 'rm -f "$TMP"' EXIT
KRM_BROWSER_TEST_OUTPUT="$TMP" node "$ROOT/tests/test-krm-browser.cjs"
node "$ROOT/tests/test-stage12-browser-port.cjs"
node "$ROOT/tests/test-stage12-worker.cjs"
cd "$BACKEND"
python -m krm_proto verify --input "$TMP"
python -m unittest discover -v
python -m compileall -q krm_proto krm_td_csc krm_stage11 krm_stage12 tests benchmarks
python -m krm_proto --help >/dev/null
python -m krm_stage12.cli --help >/dev/null
python -m krm_stage12.stage11_adapter --help >/dev/null
python -m krm_stage12.krmi_adapter --help >/dev/null
echo 'KRM BACKEND TESTS PASSED'
