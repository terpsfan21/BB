# Scheduled task: hourly data capture

The owner's priority since December 21, 2026 is collecting data to improve the models. The hub no longer needs hourly
updates. This replaces the task "CBB Hub: hourly odds snapshot and refresh" (`trig_01UimsgRAEuZGnENcCcuowrV`).

- **Name:** CBB data capture: hourly odds and results
- **Schedule:** `CRON_TZ=America/New_York 47 6-23 * * *`
- **Changes:** starts at 6:47 AM instead of 11:47 AM, renews the odds collector every run so its two-hour limit leaves no
  gap, retries missing or stale predictions, and refreshes the hub once a day in this task. The signals task still refreshes it twice.

## Prompt

```text
Hourly CBB data capture (routine, unattended). The owner's priority since 2026-12-21 is collecting data to improve the models; the CBB Hub page no longer needs hourly updates. Do only this, with no code changes and nothing under frozen/ touched.
A. Private backup, restore check (do this before anything else): if /home/user/bb-private-data/.git does not exist, run git clone --depth 1 https://github.com/terpsfan21/bb-private-data /home/user/bb-private-data once (timeout 600000). Then, only if /home/user/BB/data/raw/leans/torvik_fanduel_gap.csv does not exist (a fresh container), run cd /home/user/BB && scripts/backup_private.sh --restore so the saved logs come back before any step writes new ones. If the clone or restore fails in a fresh container, report it and stop, and do not run step 6.
B. Latest code: cd /home/user/BB && git pull -q --rebase --autostash origin claude/laughing-einstein-k2b9pr (if it fails, note the error and continue).
0. Odds collector. It is stopped by the two-hour background limit, so renew it every run to avoid gaps: cd /home/user/BB && pgrep -f "^python3 src/poll_propline.py" (keep the ^ so the check does not match itself). If it prints a process id whose age (ps -o etimes= -p <id>) is over 3000 seconds, stop that one process with kill <id> and wait 3 seconds. If no collector is running now, start exactly one with Bash run_in_background (timeout 7200000): cd /home/user/BB && PROPLINE_API_KEY=proxy-injected python3 src/poll_propline.py >> data/raw/propline/collector.log 2>&1 . The value is a placeholder; the environment's saved secret supplies the real key. Never run two at once and never make any other PropLine request.
1. python3 src/forward_log.py odds (if it fails, note the error and continue)
2. python3 src/forward_log.py ensure (it predicts again only when today's prediction run is missing or used old ratings and fresh ones can be saved; otherwise it does nothing. If it fails, do not retry and do not fix anything: note the error verbatim and continue)
3. Commit the forward logs (the owner asked for this on 2026-12-09): git add data/forward and nothing else. Never add anything under data/raw, never add code or other files, and leave any other uncommitted change exactly as it is. If something is staged, commit with message "Forward log: odds snapshot <UTC date and time>" ending with the session's standard attribution lines, then git push -u origin claude/laughing-einstein-k2b9pr (on a rejected push: git pull --rebase --autostash, then push once more). If nothing changed, skip.
4. Hub refresh, only when the hour in America/New_York is 11 (check with TZ=America/New_York date +%H); in every other hour skip steps 4 and 5: python3 src/export_hub.py --no-fetch (it can take two to three minutes; timeout 600000)
5. With Artifact publish file_path /home/user/BB/reports/cbb_hub/index.html, url https://claude.ai/artifact/VGitVFL8B9VGqiJ56DHe1h, files {"data.json": "data/raw/hub_export/cbb_hub_latest.json"} (no capabilities, icon or other arguments).
6. Private backup (the owner asked for this on 2026-12-09): cd /home/user/BB && scripts/backup_private.sh (timeout 600000). It pushes the private logs to the private repository terpsfan21/bb-private-data only. If it fails, note the error and continue.
Phone alerts were switched off by the owner on 2026-12-16: send no phone notification from this routine.
Reply in one sentence: the "ensure: ..." or "predict ..." line, the last line of data/raw/propline/collector.log, whether the commit was pushed, the "backup: ..." line, and any error verbatim (at 11 AM also whether the hub publish succeeded). If a step other than B, 1, 2, 4, 5 or 6 fails, report it and stop; do not attempt fixes.
```
