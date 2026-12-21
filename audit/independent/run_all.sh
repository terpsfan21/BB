#!/bin/bash
# Reproduces every number in reports/independent_audit/.  Needs the private backup restored first:
#   BB_PRIVATE_BACKUP=../bb-private-data scripts/backup_private.sh --restore
set -euo pipefail
cd "$(dirname "$0")/../.."
for s in historical altline live market totals leakage selection diagnosis protocol export_bets write_reports; do
  echo "== $s"; python3 "audit/independent/$s.py" > "data/raw/independent_audit_cache/$s.log" 2>&1 || { tail -20 "data/raw/independent_audit_cache/$s.log"; exit 1; }
done
python3 audit/independent/recalculate.py data/raw/independent_audit/handoff reports/independent_audit/results.json
python3 src/integrity/hub.py
