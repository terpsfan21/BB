"""Offline checks and private SQLite snapshot helper. No git, network, deployment or restore writes."""
import argparse
from contextlib import closing
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .health import readonly


def checksum(path):
    with open(path,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def verify(path, expected):
    if checksum(path)!=expected:
        raise ValueError('snapshot digest mismatch')
    # Immutable mode is only for finalized, standalone backup copies.
    with closing(readonly(path,immutable=True)) as db:
        if [r[0] for r in db.execute('PRAGMA integrity_check')]!=['ok'] or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('damaged snapshot')
        mismatches=db.execute('''SELECT COUNT(*) FROM polls p WHERE job='odds' AND status IN ('ok','empty')
            AND (listings IS NULL OR accepted IS NULL OR issues IS NULL OR
            listings!=(SELECT COUNT(*) FROM quotes q WHERE q.poll_id=p.poll_id) OR
            accepted!=(SELECT COALESCE(SUM(valid),0) FROM quotes q WHERE q.poll_id=p.poll_id) OR
            issues!=(SELECT COUNT(*) FROM rejects r WHERE r.poll_id=p.poll_id))''').fetchone()[0]
        if mismatches:
            raise ValueError('snapshot row count mismatch')
        counts={k:db.execute('SELECT COUNT(*) FROM '+k).fetchone()[0] for k in ('polls','quotes','rejects')}
        counts['latest_completion_utc']=db.execute('SELECT MAX(completed_utc) FROM polls').fetchone()[0]
    return dict(sha256=expected,**counts)


def snapshot(source,destination):
    """Unique output only. SQLite online backup gives a consistent copy even with an active writer."""
    destination=Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(dir=destination.parent) as td:
        temp=Path(td)/'snapshot.sqlite3'
        temp.touch(mode=0o600)
        with closing(readonly(source)) as src, closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
        meta=verify(temp,checksum(temp))
        os.link(temp,destination)
        return meta


def audit_raw(raw):
    """Disaster-recovery smoke test of an already materialized private backup, excluding secret-bearing logs."""
    raw=Path(raw)
    polls=(raw/'quote_polls.txt').read_text().splitlines()
    inventory=[]
    observed=set()
    counts=0
    for p in [raw/'quotes.csv',*sorted((raw/'daily').glob('*.csv.gz'))]:
        opener=gzip.open if p.suffix=='.gz' else open
        size=0
        with opener(p,'rt',newline='',encoding='utf-8') as stream:
            rows=csv.reader(stream)
            header=next(rows)
            if header[0]!='obs_ts_utc' or len(header)!=11:
                raise ValueError('unknown quote schema')
            for row in rows:
                if len(row)!=len(header):
                    raise ValueError('partial row')
                observed.add(row[0])
                size+=1
        counts+=size
        inventory.append(dict(file=p.name,bytes=p.stat().st_size,rows=size,sha256=checksum(p)))
    unknown=observed-set(polls)
    if unknown:
        raise ValueError('quote timestamps lack poll markers')
    return dict(files=inventory,rows=counts,polls=len(polls),polls_without_rows=len(set(polls)-observed),
                quote_polls_digest=checksum(raw/'quote_polls.txt'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest='job',required=True)
    check=actions.add_parser('verify')
    check.add_argument('path')
    check.add_argument('digest')
    copy=actions.add_parser('snapshot')
    copy.add_argument('source')
    copy.add_argument('destination')
    actions.add_parser('audit-raw').add_argument('raw')
    a=parser.parse_args()
    if a.job=='verify':
        result=verify(a.path,a.digest)
    elif a.job=='snapshot':
        result=snapshot(a.source,a.destination)
    else:
        result=audit_raw(a.raw)
    print(json.dumps(result,indent=2))
