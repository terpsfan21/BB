"""Append-only, hash-chained private journals. One JSON line per entry, one file per stream and month."""
import datetime as dt
import json
import os
from pathlib import Path

from research_v4.pregame.pricing import digest

ROOT = Path(__file__).resolve().parents[2]
OPS = Path(os.environ.get("CBB_OPS_DIR", ROOT / "data/raw/v5_ops"))
ZERO = "0" * 64


def now():
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def pack(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Damaged(Exception):
    pass


def read(folder):
    """Every entry in order, with the chain checked. Raises on any edit, gap or removal inside the file set."""
    prev, seq, out = ZERO, 0, []
    for path in sorted(Path(folder).glob("*.jsonl")):
        lines = path.read_bytes().split(b"\n")
        if lines.pop() != b"":
            raise Damaged(f"{path.name} ends in the middle of a line")
        for line in lines:
            r = json.loads(line)
            h = r.pop("h")
            if r["prev"] != prev or r["seq"] != seq + 1 or digest(r) != h:
                raise Damaged(f"{path.name} entry {r.get('seq')} does not continue the chain")
            prev, seq = h, r["seq"]
            out.append({**r, "h": h})
    return out


def heads(folder):
    """{stream: (number, hash) of its last entry}. Published twice a day, so that removing the end of a journal later would show."""
    out = {}
    for d in sorted(p for p in Path(folder).iterdir() if p.is_dir()) if Path(folder).exists() else []:
        files = sorted(d.glob("*.jsonl"))
        lines = files[-1].read_bytes().split(b"\n")[:-1] if files else []
        if lines:
            r = json.loads(lines[-1])
            out[d.name] = (r["seq"], r["h"])
    return out


def missing_anchors(folder, anchors):
    """Published (stream, number, hash) rows that the journals no longer contain."""
    have = {}
    for stream in {a[0] for a in anchors}:
        have[stream] = {e["seq"]: e["h"] for e in read(Path(folder) / stream)} if (Path(folder) / stream).exists() else {}
    return [a for a in anchors if have[a[0]].get(int(a[1])) != a[2]]


class Journal:
    """The caller must hold the engine lock: one writer."""

    def __init__(self, folder, clock=now):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.repair()
        self.entries = read(self.folder)
        last = self.entries[-1] if self.entries else None
        self.head, self.seq = (last["h"], last["seq"]) if last else (ZERO, 0)

    def repair(self):
        """A crash can leave half a line at the end. It was never an entry; keep the bytes aside and cut it off."""
        files = sorted(self.folder.glob("*.jsonl"))
        if files and (data := files[-1].read_bytes()) and not data.endswith(b"\n"):
            cut = data.rfind(b"\n") + 1
            files[-1].with_suffix(f".torn-{iso(self.clock())[:19].replace(':', '')}").write_bytes(data[cut:])
            with files[-1].open("r+b") as f:
                f.truncate(cut)

    def add(self, kind, **body):
        t = self.clock()
        r = dict(seq=self.seq + 1, kind=kind, recorded_utc=iso(t), prev=self.head, body=body)
        r["h"] = digest(r)
        last = max((p.name for p in self.folder.glob("*.jsonl")), default="")
        with (self.folder / max(last, f"{t:%Y-%m}.jsonl")).open("ab") as f:       # a clock stepping back must not reopen an older file
            f.write(pack(r).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())
        self.head, self.seq = r["h"], r["seq"]
        self.entries.append(r)
        return r
