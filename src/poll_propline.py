"""Collect one CBB odds snapshot per 90-second UTC slot on a private Linux host."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError

from export_hub import PL_DIR, fetch_propline

DAY = 86_400
INTERVAL = 90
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


def run(directory, once):
    directory.mkdir(parents=True, exist_ok=True)
    state_file = directory / "collector_state.json"
    with (directory / "collector.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("A PropLine collector is already running")
        state = json.loads(state_file.read_text()) if state_file.exists() else {}
        while True:
            now = time.time()
            slot = int(now) // INTERVAL
            blocked = state.get("pause_until", 0)
            if now >= blocked and slot > state.get("slot", -1):
                state["slot"] = slot
                save_state(state_file, state)
                try:
                    count, headers = fetch_propline(directory / "daily")
                    state["pause_until"] = pause_until(headers, time.time())
                    print(f"PropLine: {count} pregame quotes, {headers.get('X-Daily-Remaining', '?')} requests left", flush=True)
                except HTTPError as error:
                    if error.code in {401, 403}:
                        raise SystemExit(f"PropLine access denied (HTTP {error.code}); check the host's key")
                    state["pause_until"] = pause_until(error.headers, time.time(), error.code)
                    print(f"PropLine HTTP {error.code}; waiting for the next allowed slot", flush=True)
                except (URLError, TimeoutError, ValueError) as error:
                    print(f"PropLine poll failed ({type(error).__name__}); waiting for the next slot", flush=True)
                save_state(state_file, state)
            if once:
                return
            wake = max((slot + 1) * INTERVAL, state.get("pause_until", 0))
            time.sleep(max(0.1, wake - time.time()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Attempt at most one snapshot in the current slot")
    args = parser.parse_args()
    if not os.environ.get("PROPLINE_API_KEY"):
        raise SystemExit("Set PROPLINE_API_KEY in this host's environment before starting the collector")
    run(Path(PL_DIR), args.once)
