"""Sanitized, offline diagnostics for the existing PropLine collector. No deployment API."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

UTC = timezone.utc
END = datetime(2027, 4, 15, 4, tzinfo=UTC)
HEADER = "obs_ts_utc pl_event away home commence_utc book market point price1 price2 book_ts_utc".split()
BOOKS = ("DraftKings", "FanDuel", "BetMGM", "Pinnacle")
BOUNDARIES = dict(activation=False, performs_registration=False, order_capability=False,
                  incremental_cost_usd=0, cash_stake=0, evidence_only=True)
EXTERNAL = (
    "service_identity_and_single_writer_across_hosts",
    "clock_sync_and_durable_storage",
    "provider_zero_overage_cap_reset_shared_usage_and_host_cost",
    "restore_remote_ref_independent_anchor_and_restart_drill",
    "all_four_books_two_strikes_suspensions_and_receipt_clocks",
    "pre_open_state_mapping_history_schedule_boxes_and_ratings",
    "approved_versions_preregistration_blind_journals_and_shutdown",
)


def stamp(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError
    return t.astimezone(UTC)


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError
    return path


def read_json(path):
    doc = json.loads(regular(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError
    return doc


def markers(root):
    raw = regular(root / "quote_polls.txt").read_text(encoding="utf-8").splitlines()
    times = [stamp(s) for s in raw]
    if not times or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError
    return dict(zip(raw, times))


def lock_held(path, table):
    """Never acquire a lock. A namespace-local match says nothing about other hosts."""
    info = regular(path).stat()
    key = os.major(info.st_dev), os.minor(info.st_dev), info.st_ino
    for line in table.read_text(encoding="ascii").splitlines():
        parts = line.split()
        if len(parts) >= 6 and parts[1] == "FLOCK" and parts[3] == "WRITE":
            major, minor, inode = parts[5].split(":")
            if (int(major, 16), int(minor, 16), int(inode)) == key:
                return True
    return False


def window(slots, end):
    start = end - 720
    gap = longest = occupied = 0
    for slot in range(start, end):
        if slot in slots:
            occupied += 1
            gap = 0
        else:
            gap += 1
            longest = max(longest, gap)
    return dict(expected=720, occupied=occupied, missing=720 - occupied,
                longest_gap_slots=longest, meets_target=occupied >= 713)


def host(root, now, table=Path("/proc/locks")):
    """Inspect only fixed local evidence paths. Omit paths, free text and identifiers."""
    if now.utcoffset() is None:
        raise ValueError
    now = now.astimezone(UTC)
    epoch = now.timestamp()
    result = dict(checked_utc=now.isoformat(), before_shutdown=now < END,
                  external_verification_required=EXTERNAL,
                  baseline_requests_per_utc_day=816, reserve=40)
    checks = {"before_shutdown": now < END}
    errors = (OSError, ValueError, TypeError, OverflowError, KeyError, AttributeError)
    try:
        times = list(markers(root).values())
        age = (now - times[-1]).total_seconds()
        slots = {int(t.timestamp() // 120) for t in times}
        day = window(slots, int(epoch // 86400) * 720)
        rolling = window(slots, int(epoch // 120))
        result.update(last_poll_utc=times[-1].isoformat(), seconds_since_poll=round(age, 3),
                      previous_utc_day=day, rolling_closed_day=rolling)
        checks.update(recent_poll=0 <= age <= 240, previous_day_99=day["meets_target"],
                      rolling_day_99=rolling["meets_target"])
    except errors:
        checks["ordered_markers"] = False
    try:
        state = read_json(root / "collector_state.json")
        for key, seconds in (("odds_slot", 120), ("injuries_slot", 900)):
            slot = state.get(key)
            checks[key + "_recent_attempt"] = (type(slot) is int and
                                                0 <= int(epoch // seconds) - slot <= 1)
        pause = state.get("pause_until")
        checks["pause_clear"] = (type(pause) in (int, float) and math.isfinite(pause)
                                 and 0 <= pause <= epoch)
    except errors:
        checks["readable_state"] = False
    try:
        path = root / "availability" / "injuries_latest.json"
        if path.parent.is_symlink():
            raise ValueError
        snap = read_json(path)
        age = (now - stamp(snap["captured_utc"])).total_seconds()
        result["availability_age_seconds"] = round(age, 3)
        checks["recent_availability"] = isinstance(snap["players"], list) and 0 <= age <= 1800
    except errors:
        checks["recent_availability"] = False
    try:
        checks["local_lock_observed"] = lock_held(root / "collector.lock", table)
    except errors:
        checks["local_lock_observed"] = None
    try:
        result["free_mib"] = shutil.disk_usage(root).free // (1024 ** 2)
        checks["free_space_observed"] = result["free_mib"] > 0
    except errors:
        checks["free_space_observed"] = False
    return dict(result, local_checks=checks, checks_passed=all(checks.values()))


def files(root):
    """Describe exactly the legacy odds files plus ancillary status and incident files."""
    paths = [root / "quote_polls.txt", root / "availability" / "injuries_latest.json"]
    if (root / "availability").is_symlink():
        raise ValueError
    legacy = root / "quotes.csv"
    if legacy.exists() or legacy.is_symlink():
        paths.append(legacy)
    for sub, suffix in (("daily", ".csv.gz"), ("odd_quotes", ".csv")):
        directory = root / sub
        if directory.is_symlink():
            raise ValueError
        if directory.exists():
            paths.extend(sorted(p for p in directory.iterdir() if p.name.endswith(suffix)))
    return {p.relative_to(root): regular(p) for p in paths}


def inventory(root):
    """Use only on a settled snapshot. Refuse files changing during the read."""
    def identities(paths):
        out = {}
        for name, path in paths.items():
            st = path.stat()
            out[name] = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
        return out

    paths = files(root)
    before = identities(paths)
    times = markers(root)
    availability = read_json(root / "availability" / "injuries_latest.json")
    stamp(availability["captured_utc"])
    if not isinstance(availability["players"], list):
        raise ValueError
    seen, counts, digests = set(), dict.fromkeys(BOOKS, 0), {}
    rows = 0
    for name, path in paths.items():
        with path.open("rb") as src:
            digests[name] = hashlib.file_digest(src, "sha256").digest()
        if name != Path("quotes.csv") and name.parent != Path("daily"):
            continue
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", newline="", encoding="utf-8") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, []) != HEADER:
                raise ValueError
            for row in reader:
                if len(row) != len(HEADER) or row[0] not in times:
                    raise ValueError
                seen.add(row[0])
                rows += 1
                if row[5] in counts and row[6] == "total":
                    try:
                        values = list(map(float, row[7:10]))
                        if (all(map(math.isfinite, values)) and values[0] > 0 and
                                min(abs(values[1]), abs(values[2])) >= 100):
                            counts[row[5]] += 1
                    except ValueError:
                        pass
    if not rows or before != identities(files(root)):
        raise ValueError
    report = dict(polls=len(times), rows=rows, polls_without_rows=len(times) - len(seen),
                  last_poll_utc=max(times.values()).isoformat(), two_price_totals=counts)
    return report, set(times.values()), digests, {v[:2] for v in before.values()}


def compare(source, restored):
    if source.samefile(restored):
        raise ValueError
    a, src_times, src, left = inventory(source)
    b, dst_times, dst, right = inventory(restored)
    if left & right:
        raise ValueError
    mismatches = sum(src.get(k) != dst.get(k) for k in src.keys() | dst.keys())
    return dict(source=a, recovered=b, missing_polls=len(src_times - dst_times),
                extra_polls=len(dst_times - src_times), differing_or_absent_files=mismatches,
                checks_passed=(mismatches == 0 and src_times == dst_times),
                independent_restore_and_remote_ref_verified=False)
