#!/bin/bash
# Copy the private logs that cannot be rebuilt into the private backup
# repository and push them. Nothing here ever goes into this public repo.
#
#   scripts/backup_private.sh            back up data/raw logs
#   scripts/backup_private.sh --restore  copy the backup into data/raw,
#                                        without overwriting newer local files
#
# Downloadable caches (Torvik, ESPN, hub bundle) are left out on purpose.
# Exception: torvik_prior holds last season's Torvik game and player files,
# which never change and can no longer be downloaded from here (captcha).
# A restore seeds the Torvik cache from it.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP="${BB_PRIVATE_BACKUP:-$HERE/../bb-private-data}"
FOLDERS="spreads parlay leans bookiebeats player_impact shootyhoops propline 4codds cbbd cbbd_validation torvik_prior wagers independent_audit"

[ -d "$BACKUP/.git" ] || { echo "backup: no clone at $BACKUP"; exit 1; }

if [ "${1:-}" = "--restore" ]; then
  for f in $FOLDERS; do
    [ -d "$BACKUP/data/raw/$f" ] || continue
    mkdir -p "$HERE/data/raw/$f"
    cp -a -u "$BACKUP/data/raw/$f/." "$HERE/data/raw/$f/"
  done
  if [ -d "$HERE/data/raw/torvik_prior" ]; then
    mkdir -p "$HERE/data/raw/torvik"
    cp -a --update=none "$HERE/data/raw/torvik_prior/." "$HERE/data/raw/torvik/"
  fi
  echo "backup: restored into data/raw"
  exit 0
fi

for f in $FOLDERS; do
  [ -d "$HERE/data/raw/$f" ] || continue
  mkdir -p "$BACKUP/data/raw/$f"
  cp -a "$HERE/data/raw/$f/." "$BACKUP/data/raw/$f/"
done
rm -f "$BACKUP/data/raw/propline/collector.lock"

cd "$BACKUP"
git add -A data
if git diff --cached --quiet; then
  echo "backup: nothing new"
  exit 0
fi
git commit -q -m "Backup $(date -u +%Y-%m-%dT%H:%MZ)"
git -c push.negotiate=true push -q -u origin HEAD 2>&1 | grep -v "negotiation" || true
echo "backup: pushed $(git rev-parse --short HEAD), $(git ls-files | wc -l) files"
