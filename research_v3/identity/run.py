"""Build the crosswalk, validate it, lock it, then measure coverage only."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from .check import verify
from .match import KEY, attach_espn, events, files, match, schedule, supplement


def extract_lines(folder, d):
    rows = []
    for _, path in files(folder):
        for row in json.loads(path.read_text()):
            for quote in row.get("lines") or []:
                rows.append((row["gameId"], quote["provider"], quote.get("overUnderOpen"),
                             quote.get("overUnder")))
    l = pd.DataFrame(rows, columns=["game_id", "book", "reported_open", "reported_total"]).drop_duplicates()
    if l.duplicated(["game_id", "book"]).any():
        raise ValueError("Conflicting archive records, no observation times to resolve")
    l = l.merge(d.loc[d.game_id.notna(), KEY + ["game_id", "canonical_game_id", "verified_identity"]],
                how="inner", on="game_id", validate="m:1")
    l["source"] = "CBBD_lines"
    l["has_open"] = l.reported_open.between(80, 250)
    l["has_total"] = l.reported_total.between(80, 250)
    l["both"] = l.has_open & l.has_total
    # These summaries have neither offer receipt timestamps nor two-sided prices.
    l["eligible_execution"] = False
    return l


def audit_coverage(path, d, lines, espn, out):
    # Retrospective denominator only. Collision labels are never returned to the resolver.
    g = pd.read_parquet(path, columns=KEY + ["date", "t1_pts", "t2_pts", "close_total"])
    audit = d.merge(g, on=KEY + ["date"], validate="1:1")
    points = audit[["t1_pts", "t2_pts"]]
    audit["legacy_collision"] = audit.assign(lo=points.min(axis=1), hi=points.max(axis=1)).duplicated(
        ["season", "date", "lo", "hi"], keep=False)
    audit["has_prior_close"] = audit.close_total.notna()
    audit["cbbd"] = audit.game_id.notna()
    audit["extra"] = audit.status.eq("espn_schedule")
    audit["matched"] = audit.cbbd | audit.extra
    audit["confirmed_source"] = audit.source_check.eq("confirmed")
    audit["strict"] = audit.status.eq("exact")
    audit["offset"] = audit.status.eq("midnight_review")
    audit["verified"] = audit.verified_identity
    for col in ["has_open", "has_total", "both"]:
        audit[col] = audit.game_id.isin(lines.loc[lines[col], "game_id"])
    audit["verified_total"] = audit.has_total & audit.verified
    audit["verified_pair"] = audit.both & audit.verified
    audit["espn_archive"] = audit.espn_id.isin(espn.loc[espn.total.between(80, 250), "espn_id"])
    audit["verified_any_total"] = audit.verified & (audit.espn_archive | audit.has_total)
    audit["games"] = 1
    counts = ["games", "has_prior_close", "cbbd", "extra", "matched", "strict", "offset", "prior_schedule", "same_season_audit",
              "confirmed_source", "verified", "has_open", "has_total", "both", "verified_total", "verified_pair",
              "espn_archive", "verified_any_total"]
    audit.groupby(["season", "legacy_collision"])[counts].sum().to_csv(out / "coverage.csv")
    audit.loc[audit.legacy_collision, KEY + ["status", "verified", "has_open", "has_total",
                                            "espn_archive"]].to_csv(out / "collision_audit.csv", index=False)
    groups = lines.merge(audit[KEY + ["legacy_collision"]], on=KEY, validate="m:1")
    priced = groups[groups.verified_identity]
    priced.groupby(["season", "book", "legacy_collision"])[["has_open", "has_total", "both"]].sum().to_csv(
        out / "book_coverage.csv")
    return {k: v[counts].sum().astype(int).to_dict()
            for k, v in [("all", audit), ("collision", audit[audit.legacy_collision])]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--processed", type=Path, default=Path("data/processed"))
    p.add_argument("--lines", type=Path, default=Path("data/raw/cbbd/lines"))
    p.add_argument("--games", type=Path, default=Path("data/raw/cbbd/games"))
    p.add_argument("--out", type=Path, default=Path("work3/identity"))
    args = p.parse_args()
    root, out = args.processed, args.out
    out.mkdir(exist_ok=True, parents=True)
    g = schedule(root / "games.parquet")
    e = attach_espn(events(args.lines), args.games)
    d, orphan = match(g, e)
    d = supplement(verify(g, e, d))
    if not d.canonical_game_id.is_unique or d.espn_id.dropna().duplicated().any():
        raise ValueError("Non-unique identity")
    # This completes the identity process before any outcomes or betting fields are loaded.
    d.to_parquet(out / "events.parquet", index=False)
    d.to_csv(out / "mapping.csv", index=False)
    orphan.to_parquet(out / "orphans.parquet", index=False)
    d.loc[~d.verified_identity].to_csv(out / "review.csv", index=False)
    digest = hashlib.sha256((out / "mapping.csv").read_bytes()).hexdigest()
    (out / "mapping.sha256").write_text(digest + "  mapping.csv\n")
    l = extract_lines(args.lines, d)
    l.to_parquet(out / "lines.parquet", index=False)
    espn = pd.read_parquet(root / "odds_books.parquet").merge(
        d.loc[d.espn_id.notna(), KEY + ["game_id", "espn_id", "canonical_game_id", "verified_identity"]],
        on=["season", "espn_id"], validate="m:1")
    espn["eligible_execution"] = False
    espn.to_parquet(out / "espn_books.parquet", index=False)
    out_dict = audit_coverage(root / "games.parquet", d, l, espn, out)
    out_dict.update(mapping_sha256=digest, unique_source_events=len(e), source_unassigned=len(orphan),
                    games_files=sum(len(list((args.games / str(y)).glob("*.parquet"))) for y in range(2018, 2023)),
                    source_conflicts=int(d.source_check.eq("source_conflict").sum()),
                    role_conflicts=int(d.role_conflict.sum()))
    (out / "summary.json").write_text(json.dumps(out_dict, indent=2) + "\n")
    print(json.dumps(out_dict))


if __name__ == "__main__":
    main()

