#!/usr/bin/env bash
# Run a headless Locust load test and save an HTML report.
# Usage: ./locust/run_load_test.sh [HOST] [USERS] [SPAWN_RATE] [DURATION]
#
# Defaults:
#   HOST        = http://localhost:30080
#   USERS       = 200
#   SPAWN_RATE  = 10   (users added per second — ramps 10→200 over ~2 min)
#   DURATION    = 180s

set -euo pipefail

HOST="${1:-http://localhost:30080}"
USERS="${2:-200}"
SPAWN_RATE="${3:-10}"
DURATION="${4:-180s}"
REPORT_DIR="reports"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
REPORT_FILE="${REPORT_DIR}/load_test_${TIMESTAMP}.html"
CSV_PREFIX="${REPORT_DIR}/load_test_${TIMESTAMP}"

mkdir -p "${REPORT_DIR}"

echo "======================================"
echo "  SDL Experiment Queue — Load Test"
echo "======================================"
echo "  Host        : ${HOST}"
echo "  Users       : ${USERS}"
echo "  Spawn rate  : ${SPAWN_RATE}/s"
echo "  Duration    : ${DURATION}"
echo "  HTML report : ${REPORT_FILE}"
echo "======================================"
echo ""

locust \
  --headless \
  --locustfile locust/locustfile.py \
  --host "${HOST}" \
  --users "${USERS}" \
  --spawn-rate "${SPAWN_RATE}" \
  --run-time "${DURATION}" \
  --html "${REPORT_FILE}" \
  --csv "${CSV_PREFIX}" \
  --only-summary

echo ""
echo "Load test complete. Report saved to ${REPORT_FILE}"
