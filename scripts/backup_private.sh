#!/bin/bash
# Copy the private logs that cannot be rebuilt into the private backup
# repository, push them, and check that the remote really has them.
# Nothing here ever goes into this public repo.
#
#   scripts/backup_private.sh            back up data/raw logs
#   scripts/backup_private.sh --restore  copy the backup into data/raw,
#                                        without overwriting newer local files
#   scripts/backup_private.sh --verify   clone the remote afresh and compare
#
# A failure is reported and gives a nonzero exit status. Until 2026-12-25 this
# script printed "pushed" even when GitHub had rejected the push.
#
# Downloadable caches (Torvik, ESPN, hub bundle) are left out on purpose.
# Exception: torvik_prior holds last season's Torvik game and player files,
# which never change and can no longer be downloaded from here (captcha).
# A restore seeds the Torvik cache from it.
exec python3 "$(cd "$(dirname "$0")" && pwd)/backup_private.py" "$@"
