"""Local research log. Immutability triggers are guardrails, not tamper-proof storage."""
from pathlib import Path
import hashlib
import json
import sqlite3
import importlib.metadata
import pandas as pd
from .inputs import assemble, utc
from .policy import evaluate, START, UNBLIND

PKG = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = PKG/"artifacts/model.json"


def canonical(obj):
    return json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))


def digest(body):
    return hashlib.sha256(body).hexdigest()


def fingerprint(root,model_path):
    files = [PKG/"features.py",PKG/"estimator.py"] + sorted((PKG/"ops").glob("*.py"))
    return dict(code={str(p.relative_to(PKG)):digest(p.read_bytes()) for p in files},
                model=digest(Path(model_path).read_bytes()),
                teams=digest((Path(root)/"processed/team_map.csv").read_bytes()),
                packages={p:importlib.metadata.version(p) for p in ["numpy","pandas","scipy","scikit-learn"]})


def database(path):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    c = sqlite3.connect(path,timeout=30)
    for table,schema in dict(
        frozen="id INTEGER PRIMARY KEY CHECK(id=1), stamp TEXT, manifest TEXT",
        runs="id INTEGER PRIMARY KEY, stamp TEXT, audit TEXT, attempts TEXT",
        receipts="day TEXT PRIMARY KEY, stamp TEXT, sha TEXT",
        locked="event TEXT PRIMARY KEY, stamp TEXT, eligible INT, body TEXT"
    ).items():
        c.execute(f"CREATE TABLE IF NOT EXISTS {table} ({schema})")
        for verb in ("DELETE","UPDATE"):
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS guard_{table}_{verb}
                         BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END""")
    c.execute("PRAGMA recursive_triggers=ON")
    return c


def validate_model(model):
    u = model.get("uncertainty",{}).get("open",{})
    if (model.get("version")!="totals_research_v2" or model.get("train_through")!=2026
        or any(k not in u for k in ["q05","q10","q90","q95","calibration_cov","integer_push"])):
        raise ValueError("Incomplete or wrong model artifact")


def freeze(c, root, path):
    validate_model(json.loads(Path(path).read_text()))
    manifest = canonical(fingerprint(root,path))
    t = pd.Timestamp.now(tz="UTC")
    if t>=UNBLIND:
        raise ValueError("Research window has ended")
    with c:
        c.execute("INSERT INTO frozen VALUES(1,?,?)",(t.isoformat(),manifest))
    return {"frozen":t.isoformat(),"manifest_sha256":digest(manifest.encode()),
            "eligible_after":max(START,t).isoformat(),"unblind":UNBLIND.isoformat()}


def verify(c, root, path):
    info = c.execute("SELECT stamp,manifest FROM frozen WHERE id=1").fetchone()
    if info is None or canonical(fingerprint(root,path))!=info[1]:
        raise ValueError("Missing freeze or model, team map, code or package drift")
    return utc(info[0])


def capture(c, audit, seen):
    day,sha = audit["source_date"], audit["ratings_sha256"]
    prev = c.execute("SELECT stamp,sha FROM receipts WHERE day=?",(day,)).fetchone()
    if prev:
        if sha!=prev[1] or utc(prev[0])>=utc(audit["deadline_utc"]):
            raise ValueError("Ratings changed or deadline moved")
        return utc(prev[0])
    if seen>=utc(audit["deadline_utc"]):
        raise ValueError("Ratings not witnessed before first tip or 16:00 UTC")
    c.execute("INSERT INTO receipts VALUES(?,?,?)",(day,seen.isoformat(),sha))
    return seen


def save(c, now, audit, rows, frozen):
    eligible = now>=START and now>frozen and now<UNBLIND
    before = c.total_changes
    for r in rows:
        if not r["scored"]:
            continue
        c.execute("INSERT OR IGNORE INTO locked VALUES(?,?,?,?)",
                  (r["event"],now.isoformat(),int(eligible),canonical(r)))
    added = c.total_changes-before
    c.execute("INSERT INTO runs(stamp,audit,attempts) VALUES(?,?,?)",
              (now.isoformat(),canonical(audit),canonical(rows)))
    return added


def run(c, root, path):
    frozen = verify(c,root,path)
    model = json.loads(Path(path).read_text())
    t0 = pd.Timestamp.now(tz="UTC")
    recent = c.execute("SELECT stamp FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if recent and utc(recent[0])>=t0:
        raise ValueError("Clock regressed since last attempt")
    if t0>=UNBLIND or t0<=frozen:
        raise ValueError("Run outside authorized period or system clock regressed")
    try:
        p,x,audit = assemble(root,t0)
        with c:
            c.execute("BEGIN IMMEDIATE")
            now = pd.Timestamp.now(tz="UTC")
            receipt = capture(c,audit,now)
            # Files were filtered as of t0. Nothing received in the course of scoring is used.
            rows = evaluate(p,x,model,now,receipt)
            finish = pd.Timestamp.now(tz="UTC")
            for rec in rows:
                if finish>=utc(rec["tip"]) or (rec["scored"] and
                        finish-utc(rec["observed_at"])>pd.Timedelta(minutes=15)):
                    rec.update(scored=False,paper_side="PASS",reason="EXPIRED_DURING_RUN")
            if finish>=UNBLIND or (t0<START<=finish):
                raise ValueError("Decision crossed cohort boundary")
            added = save(c,finish,audit,rows,frozen)
        return {"time":finish.isoformat(),"new":added, "eligible":finish>=START,
                "attempts":len(rows),"reasons":pd.Series([r["reason"] for r in rows]).value_counts().to_dict()}
    except Exception as exc:
        with c:
            c.execute("INSERT INTO runs(stamp,audit,attempts) VALUES(?,?,?)",
                      (t0.isoformat(),canonical(dict(failure=str(exc))),"[]"))
        raise

