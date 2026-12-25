# Collector evidence for the 2026–27 pilot

Use Python 3.11 or later. Run from a separate copy of the V5 research tree, inside the **original private Linux service namespace**. Leave the production checkout, lock, schedules, API and live storage alone. Replace the raw path only if the running collector uses another directory.

```bash
python3 -B -m research_v5.ops host /home/user/BB/data/raw/propline
```

Return only the printed JSON. Do not send logs, keys, shell history, hostnames, command lines, private data or provider responses. No credential is required. This tool reads the poll file, collector state, latest availability file, local lock table and free disk count. It never contacts a provider, starts a service, reads a journal or places an order. Its activation and cost fields describe the diagnostic alone.

A nonzero exit indicates missing evidence or a failed local check. Treat errors as unknown. A zero exit only means the named local checks passed. Marker age must be between zero and 240 seconds. The previous UTC day and the latest 720 closed two-minute slots each need at least 713 occupied slots. Duplicate slots earn no extra credit. Duplicate or out-of-order timestamps invalidate the marker check. State slots indicate **attempts**. A recent availability file within 30 minutes is no proof of historical vintages. A local lock can belong to an unrelated process. Independently verify ownership and exclude competing hosts. Free space alone cannot establish persistence or capacity.

## Private restore comparison

Use independent, access-controlled, immutable copies of the legacy raw directory from the **same backup cutoff**. Supply a frozen host snapshot and a separate restore from the confirmed remote private ref. Never compare the running directory or restore over it.

```bash
python3 -B -m research_v5.ops compare "$FROZEN_RAW_DIR" "$RESTORED_RAW_DIR"
python3 -B -m unittest -v research_v5.ops.test_evidence
```

The comparison checks exact file bytes and paths for poll markers, the latest availability snapshot, legacy quotes when present, daily quote shards and incident CSVs. It rejects shared files, unreadable data, a changed inventory during a read, damaged gzip, malformed quote rows and unmatched quote timestamps. Only counts and timestamps leave the diagnostic. Empty polls and per-book totals with two numeric American prices are reported separately. Equal copies can still share an upstream omission. Verify commit, provenance and independent custody separately. For any V4 sidecar, also follow the existing SQLite snapshot and trusted-digest restore procedure in research_v4/collector/README.md. Compare its poll IDs and last completion to the source snapshot. Do the same for separately controlled ingestion and paper records. This command covers only the listed legacy files.

## Before any enrollment

1. Verify the plan, shared usage, provider reset clock, hard zero-overage protection and existing free host capacity independently. The inherited cadence assumes 720 odds and 96 availability calls per UTC day plus a 40-call reserve, before other consumers. Confirm remaining quota for the rest of the day. Unknown limits block activation. Never run a second loop, use a paid fallback or backfill.
2. Verify synchronized clocks, single service ownership, persistent disk, reboot recovery, alerts, restore evidence and a full day of usable prices from all four books. Treat two missed periods, uncompleted writes, clock errors and unexpected quota changes as incidents. The legacy format cannot verify opposing strikes or complete first-listing evidence. Require audited raw listings, suspensions and receipt clocks.
3. Require actual pre-observation receipts for the schedule, identities, boxes, history, ratings and sealed V3 artifacts. Freeze the decision rules and register before any eligible quote. Follow research_v4/pilot.json for the receipt, retention and close windows. Only independently approved trailing labels may feed V4. Keep V3 paper and V4 shadow separate, with no real stake, order path or access to protected V2 or future V3 reserve data.
4. Record first observations, passes, defects, missing listings and missing closes. Restrict monitoring to counts and failures. Require immutable checkpoints, independently controlled grading and automatic shutdown at 2027-04-15 04:00 UTC, the end of April 14 Eastern. This diagnostic checks the deadline but cannot enforce shutdown or grant enrollment.
