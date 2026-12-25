"""Sealed bundles in V4's receipt contract, a content-addressed store, and the published states.

store/<sha256>.parquet               every table once
bundles/<slate>/<stamp>/             manifest.json, meta.json and hard links to the four tables
states/<slate>/<stamp>.jsonl         written by research_v4.pregame's own exclusive writer
rejected/<slate>/<stamp>.jsonl       a bundle the contract refused although an earlier one of that slate was accepted"""
import json
import os
import shutil
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from research_v4.pregame.build import COUNTS, FILES, GEOSHA
from research_v4.pregame.pricing import MODEL_SHA, PRE_SHA, VERSION, digest, stamp
from .sources import OPS, ROOT, iso, now, write

FROZEN = {"openers/expanded.json": MODEL_SHA, "basket/v3a.json": PRE_SHA}


def file_sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def frozen_weights():
    """work3 holds the two pinned model files; put them back from the private copy when they are gone.  Never overwrites."""
    out = {}
    for name, code in FROZEN.items():
        work, kept = ROOT / "work3" / name, OPS / "frozen" / Path(name).name
        if not work.exists() and kept.exists() and file_sha(kept) == code:
            write(work, kept.read_bytes())
        if not work.exists() or file_sha(work) != code:
            raise RuntimeError(f"frozen weights {name} missing or changed")
        if not kept.exists():
            write(kept, work.read_bytes())
        out[name] = code
    return out


def put(frame, store=None):
    """Save one table under its own hash.  -> (sha256, rows)"""
    store = Path(store or OPS / "store")
    buffer = BytesIO()
    frame.to_parquet(buffer, index=False, compression="zstd")
    code = sha256(buffer.getvalue()).hexdigest()
    if not (store / f"{code}.parquet").exists():
        write(store / f"{code}.parquet", buffer.getvalue())
    return code, len(frame)


def link(source, target):
    try:
        os.link(source, target)
    except OSError:                                                 # another file system
        shutil.copyfile(source, target)


def materialise(folder, store=None):
    """Bring back a bundle's four tables from the store.  The backup needs only store/ and the manifests."""
    folder, store = Path(folder), Path(store or OPS / "store")
    for key, spec in json.loads((folder / "manifest.json").read_text())["files"].items():
        if not (folder / f"{key}.parquet").exists():
            link(store / f"{spec['sha256']}.parquet", folder / f"{key}.parquet")
    return folder


def seal(root, tables, *, complete_through, expected, simulation=False, sealed=None, meta=None, store=None):
    """Write one immutable bundle folder under `root`, named by its seal time.
    tables: {key: (frame, or an already stored (sha256, rows), source, received_utc)}."""
    if set(tables) != set(FILES):
        raise ValueError("four tables required")
    files = {}
    for key, (table, source, received) in tables.items():
        code, rows = table if isinstance(table, tuple) else put(table[FILES[key]], store)
        files[key] = dict(source=source, rows=rows, sha256=code, received_utc=received)
    sealed = sealed or iso(now())
    manifest = dict(schema="basketball-v4.1", simulation=simulation, sealed_utc=sealed, complete_through=str(complete_through)[:10],
                    d1_finals_expected=int(expected), files=files)
    final = Path(root) / stamp(sealed).strftime("%Y%m%dT%H%M%SZ")
    work = final.with_name(f".{final.name}.{os.getpid()}")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    (work / "meta.json").write_text(json.dumps(meta or {}, indent=1, default=str) + "\n")
    materialise(work, store)
    if final.exists():
        raise FileExistsError(final)
    os.rename(work, final)
    return final


def revisions(slate, ops=None):
    folder = (ops or OPS) / "bundles" / slate
    return sorted(p for p in folder.glob("2*Z") if (p / "manifest.json").exists()) if folder.exists() else []


def read_states(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def outcome(states):
    """'' when the contract accepted the bundle, else the reason it gave for every game."""
    reasons = {s["reason"] for s in states}
    ready = any(s["status"] == "ready" for s in states)
    return next(iter(reasons)) if not ready and len(reasons) == 1 and next(iter(reasons)).split(" ")[0].endswith(("Error", "Exception")) else ""


def publish_states(folder, slate, ops=None):
    """Run V4's real-clock path on a sealed folder.  -> (path, states, rejection)"""
    from research_v4.pregame.__main__ import publish
    ops = ops or OPS
    draft, final, aside = (ops / d / slate / f"{folder.name}.jsonl" for d in ("drafts", "states", "rejected"))
    draft.unlink(missing_ok=True)                                   # left over from a crash, never published
    publish(folder, draft)
    states = read_states(draft)
    refused = outcome(states)
    earlier = any(s["status"] == "ready" for p in final.parent.glob("*.jsonl") for s in read_states(p))
    if refused and earlier:                                         # a broken revision must not displace states that were properly sealed
        final = aside
    final.parent.mkdir(parents=True, exist_ok=True)
    os.link(draft, final)                                           # exclusive: fails rather than replace
    draft.unlink()
    return final, states, refused


def input_key(schedule, box_keys, rating_rows, history_sha):
    """Identity of everything that can change a slate's states.  Receipts are left out: a second look at the same facts is not news."""
    return digest(dict(schedule=schedule, boxes=box_keys, ratings=rating_rows, history=history_sha, model=[MODEL_SHA, PRE_SHA, VERSION, GEOSHA], seasons=len(COUNTS)))
