"""Collect CBB odds and player availability on one private Linux host."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError

if __package__:
    from .export_hub import PL_DIR, fetch_propline
    from .player_availability import fetch_availability
else:
    from export_hub import PL_DIR, fetch_propline
    from player_availability import fetch_availability

DAY = 86_400
INTERVAL = 120
INJURY_INTERVAL = 900
RESERVE = 40


def next_reset(now):
    return (int(now) // DAY + 1) * DAY


def header_int(headers, key, default):
    try:
        return int(headers[key])
    except (KeyError, TypeError, ValueError):
        return default


def pause_until(headers, now, status=200):
    reset = header_int(headers, "X-Daily-Reset", next_reset(now))
    remaining = header_int(headers, "X-Daily-Remaining", None)
    if remaining is not None and remaining <= RESERVE:
        return max(now + INTERVAL, reset + 1)
    if status == 429:
        fallback = next_reset(now) - int(now)
        return now + max(INTERVAL, header_int(headers, "Retry-After", fallback))
    return 0


def save_state(path, state):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(path)


def run_due_jobs(directory, state_file, state, jobs, audit=None):
    for name, interval, fetch, destination in jobs:
        now = time.time()
        if now < state.get("pause_until", 0):
            break
        slot = int(now) // interval
        key = name + "_slot"
        if slot <= state.get(key, -1):
            continue
        state[key] = slot
        save_state(state_file, state)
        try:
            if audit is None:
                count, headers = fetch(directory / destination)
            else:
                count, headers = audit.fetch(name, slot, interval, fetch, directory / destination)
            state["pause_until"] = pause_until(headers, time.time())
            print(f"PropLine {name}: {count} rows, {headers.get('X-Daily-Remaining', '?')} requests left", flush=True)
        except HTTPError as error:
            if error.code in {401, 403} and name == "odds":
                raise SystemExit(f"PropLine odds access denied (HTTP {error.code}); check the host's key")
            state["pause_until"] = pause_until(error.headers, time.time(), error.code)
            print(f"PropLine {name} HTTP {error.code}; preserving the last snapshot", flush=True)
        except (URLError, TimeoutError, ValueError) as error:
            print(f"PropLine {name} poll failed ({type(error).__name__}); preserving the last snapshot", flush=True)
        if audit is not None:
            state["pause_until"] = max(state.get("pause_until", 0), audit.hold)
        save_state(state_file, state)


def run(directory, once, max_seconds=None):
    """max_seconds ends a shift between polls, so a successor can take the lock without losing a slot."""
    began = time.monotonic()
    directory.mkdir(parents=True, exist_ok=True)
    state_file = directory / "collector_state.json"
    jobs = (("odds", INTERVAL, fetch_propline, "daily"),
            ("injuries", INJURY_INTERVAL, fetch_availability, "availability"))
    with (directory / "collector.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("A PropLine collector is already running")
        state = json.loads(state_file.read_text()) if state_file.exists() else {}
        audit = None
        if os.environ.get("CBB_AUDIT_V4") == "1":
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from research_v4.collector.telemetry import Audit
            audit = Audit(directory.parent / "private_collector_v4", pause_until)
            state["pause_until"] = max(state.get("pause_until", 0), audit.hold)
        try:
            while True:
                run_due_jobs(directory, state_file, state, jobs, audit)
                if once:
                    return
                now = time.time()
                next_job = min((int(now) // interval + 1) * interval for _, interval, _, _ in jobs)
                wake = max(next_job, state.get("pause_until", 0))
                if max_seconds and time.monotonic() - began >= max_seconds:
                    print("PropLine shift complete", flush=True)
                    return
                time.sleep(max(0.1, wake - now))
        finally:
            if audit is not None:
                audit.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Attempt each job that is due, then exit")
    parser.add_argument("--max-seconds", type=int, help="End the shift cleanly after this many seconds")
    args = parser.parse_args()
    if not os.environ.get("PROPLINE_API_KEY"):
        raise SystemExit("Set PROPLINE_API_KEY in this host's environment before starting the collector")
    run(Path(PL_DIR), args.once, args.max_seconds)
