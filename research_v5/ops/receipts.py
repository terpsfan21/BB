"""Private local evidence for already authorized basketball inputs. No network,
scheduler, scorer, odds, outcomes, live registration, or journal integration.
Trusted external checkpoints and access controls are still required.
"""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sqlite3
from .evidence import END, stamp

KINDS=("schedule","identity","history","boxes","ratings","availability","prepared_state")
GENESIS="0"*64

def now():
    return datetime.now(timezone.utc)

def digest(number,previous,kind,completed,body_hash):
    return hashlib.sha256(f"{number}|{previous}|{kind}|{completed}|{body_hash}".encode()).hexdigest()

class Receipts:
    """A dedicated database in a private directory, on an existing Linux host."""
    def __init__(self,root,expected_anchor=None):
        root=Path(root)
        if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077 or root.stat().st_uid!=os.getuid():
            raise ValueError("private directory required")
        path=root/"pregame_receipts_v5.sqlite3"
        if not path.exists():
            if expected_anchor is not None:raise ValueError("missing archive")
            os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
        info=path.lstat()
        if path.is_symlink() or info.st_uid!=os.getuid() or info.st_mode & 0o077 or info.st_nlink!=1 or not path.is_file():
            raise ValueError("unsafe archive")
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        try:
            self.db.executescript("""
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS receipt(
             seq INTEGER PRIMARY KEY,prev TEXT NOT NULL,kind TEXT NOT NULL,
             finished TEXT NOT NULL,content_hash TEXT NOT NULL,data BLOB NOT NULL,h TEXT NOT NULL UNIQUE);
            CREATE TRIGGER IF NOT EXISTS readonly_update BEFORE UPDATE ON receipt
             BEGIN SELECT RAISE(ABORT,'append only'); END;
            CREATE TRIGGER IF NOT EXISTS readonly_delete BEFORE DELETE ON receipt
             BEGIN SELECT RAISE(ABORT,'append only'); END;
            """)
            self.verify(expected_anchor)
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def verify(self,expected_anchor=None):
        prev=GENESIS
        last=None
        for n,(seq,pr,k,at,sha,body,h) in enumerate(self.db.execute("select * from receipt order by seq"),1):
            if (n!=seq or prev!=pr or k not in KINDS or hashlib.sha256(body).hexdigest()!=sha
                or digest(n,pr,k,at,sha)!=h or (last and stamp(at)<=last) or stamp(at)>=END):
                raise ValueError("damaged receipt chain")
            prev,last=h,stamp(at)
        if expected_anchor is not None and expected_anchor!=prev:
            raise ValueError("external anchor mismatch")
        return prev

    def receive(self,kind,payload):
        """Timestamp once bytes have arrived. Callers cannot supply a receipt time.
        Only the post-commit return time may be used as an availability bound.
        """
        if kind not in KINDS or type(payload) is not bytes or not payload:
            raise ValueError("unknown or empty input")
        sha=hashlib.sha256(payload).hexdigest()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            tail=self.db.execute("select seq,h,finished from receipt order by seq desc limit 1").fetchone()
            t=now()
            if t>=END or (tail and t<=stamp(tail[2])):raise ValueError("shutdown or clock reversal")
            seq,pr=(tail[0]+1,tail[1]) if tail else (1,GENESIS)
            at=t.isoformat()
            h=digest(seq,pr,kind,at,sha)
            self.db.execute("insert into receipt values(?,?,?,?,?,?,?)",(seq,pr,kind,at,sha,payload,h))
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        done=now()
        if not t<=done<END:raise ValueError("unusable commit time")
        return dict(kind=kind,seq=seq,available_after=done.isoformat(),content_hash=sha,anchor=h)

    def counts(self):
        return dict(self.db.execute("select kind,count(*) from receipt group by kind"))

