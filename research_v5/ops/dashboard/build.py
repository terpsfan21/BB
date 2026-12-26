"""Build the private dashboard folder: the page, the historical figures and one live snapshot.

    .venv/bin/python -m research_v5.ops.dashboard.build      ->  data/raw/v5_ops/dashboard/{index.html,history.json,live.json}

live.json is made from status.json and monitor.json, which hold clocks, counts and first quotes only. No forecast value,
later line, close or result of this season is read here. Publishing is a separate step and only live.json changes hourly.
"""
import json
from pathlib import Path
import shutil

from .. import status
from ..host import supervisors
from ..journal import OPS, iso, now

HERE = Path(__file__).parent
OUT = OPS / "dashboard"


def minutes(text):
    import datetime as dt
    return (now() - dt.datetime.fromisoformat(text.replace("Z", "+00:00"))).total_seconds() / 60 if text else None


def projections(slates):
    """Every slate that can be built. The games in use can come from an older revision, so the newest one is judged apart."""
    due = {d: x for d, x in slates.items() if x["scheduled"] and x["action"] not in ("later", "all games have started")}
    out, faults = [], False
    for d, x in due.items():
        new = x.get("newest_revision") or {}
        text = f"{d[5:]}: {x['ready']} of {x['scheduled']} games ready"
        if new.get("refused") or x["action"] == "failed":
            faults = True
            text += f", {'from an older revision; ' if x['ready'] else ''}the newest revision was refused ({new.get('refused') or '; '.join(x.get('blocked', []))[:120]})"
        elif x["ready"] < x["scheduled"]:
            text += " (" + "; ".join(f"{n}: {why or 'no reason given'}" for why, n in x.get("abstentions", {}).items())[:160] + ")"
        out.append(text)
    return "Projections", "bad" if faults else "ok" if any(x["ready"] for x in due.values()) else "wait", "; ".join(out) or "no slate can be built yet"


def health(s, m, shifts):
    """(name, state, evidence); state is ok, wait, bad or off."""
    c, b, v, i, e, j = (s.get(k) or {} for k in ("collector", "backup", "verify", "ingest", "engine", "supervisor"))
    rows = []
    age = minutes(c.get("last_success_utc"))
    rows.append(("Collector", "ok" if age is not None and age < 5 else "bad", "one request every two minutes" if age is not None and age < 5 else "no successful request in the last five minutes"))
    n = len(shifts)
    rows.append(("Automatic recovery", "ok" if n > 1 else "bad" if n == 0 else "wait",
                 f"{'a standby is ready to take over' if n > 1 else 'no standby is waiting' if n else 'nothing is running'}; {j.get('collector_restarts', 0)} collector and {j.get('engine_restarts', 0)} engine restarts this shift; checked hourly"))
    age = minutes(b.get("last_ok_utc"))
    rows.append(("Private backup", "ok" if b.get("ok") and age < 60 else "bad", "remote commit compared after every push" if b.get("ok") else "the last backup failed"))
    age = minutes(v.get("checked_utc"))
    rows.append(("Restore check", "ok" if v.get("ok") and age < 1560 else "bad", f"{v.get('identical', 0):,} files match a fresh copy, {v.get('odds_lines_readable', 0):,} odds lines readable" if v else "not run yet"))
    entries = v.get("journal_entries") or {}
    rows.append(("Journal integrity", "wait" if not entries else "ok" if v.get("ok") else "bad", f"hash chains intact over {sum(entries.values()):,} entries" if entries else "no entries yet; they start when a model is registered"))
    a = s.get("audit") or {}
    age, n = minutes(a.get("checked_utc")), a.get("draftkings") or {}
    rows.append(("First-quote audit", "wait" if not a else "ok" if a["ok"] and age < 150 else "bad", "not run yet" if not a else f"{a['fault_count']} faults found; see opener_audit.json" if not a["ok"]
                 else f"{n.get('first_quotes', 0)} DraftKings first lines worked out again from the raw log, no fault" if age < 150 else "the last audit is over two hours old"))
    age, f = minutes(i.get("started_utc")), i.get("finals") or {}
    fresh = age is not None and age < 130
    rows.append(("Basketball data", "ok" if fresh and i.get("ok", True) else "bad", f"{f.get('reconciled', 0):,} finished games agree between ESPN and Torvik" if i.get("ok", True)
                 else "the last pass reported: " + "; ".join(f"{k}: {x}" for k, x in (i.get("errors") or {}).items())[:200]))
    rows.append(projections(i.get("slates") or {}))
    for k, label in (("v3", "V3 paper trading"), ("v4", "V4 shadow"), ("v5", "V5 shadow")):
        on = (m.get("models") or {}).get(k)
        live = on and (minutes(e.get("updated_utc")) or 99) < 10
        rows.append((label, "ok" if live else "bad" if on else "off", ("registered, recording at zero stake" if live else "registered, but the engine is not writing") if on else "not registered yet"))
    return [dict(name=a, state=b, text=c) for a, b, c in rows]


def main():
    s = status.write()
    m = status.load(OPS / "monitor.json") or dict(models={}, games=[])
    c, i, e = (s.get(k) or {} for k in ("collector", "ingest", "engine"))
    keep = "last_success_utc last_poll today last_24h since_start errors_24h clock_warnings_24h availability_last_utc running_since slots".split()
    live = dict(updated_utc=iso(now()), release_utc=s["release_utc"], collector={k: c.get(k) for k in keep}, backup_utc=(s.get("backup") or {}).get("last_ok_utc"),
                restore_utc=(s.get("verify") or {}).get("checked_utc"), data_utc=i.get("started_utc"), health=health(s, m, supervisors()), models=m["models"],
                counts=dict({k: e.get(k) for k in ("first_quotes", "eligible", "reasons")}, audit={k: (s.get("audit") or {}).get(k) or {} for k in ("models", "books")}), games=m["games"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "live.json").write_text(json.dumps(live, separators=(",", ":")).replace("},{", "},\n{") + "\n")
    for name in ("index.html", "history.json"):
        shutil.copyfile(HERE / name, OUT / name)
    for r in live["health"]:
        print(f"{r['state']:5}{r['name']}: {r['text']}")
    print(OUT)


if __name__ == "__main__":
    main()
