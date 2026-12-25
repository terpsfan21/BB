"""Optional single-writer sidecar. No client, API key handling, loops, jobs or scheduler."""
import datetime as dt
import email.utils
from http.client import HTTPException
import json
from pathlib import Path
import sqlite3
import time
from urllib.error import HTTPError, URLError
import uuid

from .adapter import UTC, iso, inspect_payload, stamp

SCHEMA = """
PRAGMA foreign_keys=ON;
PRAGMA synchronous=FULL;
CREATE TABLE IF NOT EXISTS polls(
 poll_id TEXT PRIMARY KEY, job TEXT, slot INTEGER, due_utc TEXT, started_utc TEXT,
 request_utc TEXT, receipt_utc TEXT, parse_utc TEXT, completed_utc TEXT,
 status TEXT NOT NULL, http_status INTEGER, timeout_s REAL, elapsed_ms REAL,
 server_utc TEXT, clock_warning INTEGER, daily_remaining INTEGER, daily_limit INTEGER,
 reset_epoch INTEGER, retry_after_s INTEGER, pause_until_epoch REAL, retry_policy TEXT,
 response_bytes INTEGER, legacy_rows INTEGER, listings INTEGER, accepted INTEGER, issues INTEGER,
 error_class TEXT);
CREATE INDEX IF NOT EXISTS poll_slots ON polls(job,slot);
CREATE TABLE IF NOT EXISTS quotes(
 poll_id TEXT REFERENCES polls, obs_ts_utc TEXT, pl_event TEXT, away TEXT, home TEXT, commence_utc TEXT,
 book TEXT, market TEXT, point REAL, price1 REAL, price2 REAL, book_ts_utc TEXT, point2 REAL,
 suspended INTEGER, quality TEXT, valid INTEGER);
CREATE INDEX IF NOT EXISTS lookup ON quotes(pl_event, book, market);
CREATE INDEX IF NOT EXISTS quote_polls ON quotes(poll_id);
CREATE TABLE IF NOT EXISTS rejects(
 poll_id TEXT REFERENCES polls, pl_event TEXT, book TEXT, market TEXT, reason TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS reject_polls ON rejects(poll_id);
CREATE TABLE IF NOT EXISTS active(pl_event TEXT PRIMARY KEY,tip TEXT);
CREATE VIEW IF NOT EXISTS observations AS
 SELECT q.*, p.request_utc,p.receipt_utc,p.parse_utc,p.completed_utc,p.status AS poll_status
 FROM quotes q JOIN polls p USING (poll_id);
"""


def wall():
    return dt.datetime.now(UTC)


def integer(headers,name):
    try:
        n=int(headers.get(name))
        return n if 0<=n<2**62 else None
    except (TypeError,ValueError,OverflowError):
        return None


def server_time(string):
    try:
        t=email.utils.parsedate_to_datetime(string)
        return t.astimezone(UTC) if t.tzinfo else None
    except (TypeError,ValueError,OverflowError):
        return None


def policy(pause_until, headers, now, status):
    """Keep host's reserve, 429 fallback and next-slot retries. Honor Retry-After on 503 too."""
    wait=pause_until(headers,now,status)
    retry=integer(headers,'Retry-After')
    after=server_time(headers.get('Retry-After')) if retry is None else None
    if after:
        retry=max(0,int(after.timestamp()-now)+1)
    if status in (429,503) and retry:
        wait=max(wait,now+retry)
    return wait,retry


class Audit:
    def __init__(self, directory, pause_until, clock=wall, monotonic=time.monotonic):
        directory=Path(directory)
        directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path=directory/'collector_v4.sqlite3'
        self.path.touch(mode=0o600,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=5)
        self.db.executescript(SCHEMA)
        self.pause_until=pause_until
        self.clock=clock
        self.timer=monotonic
        self.hold=self.db.execute("SELECT COALESCE(MAX(pause_until_epoch),0) FROM polls").fetchone()[0]

    def close(self):
        self.db.close()

    def update(self,**fields):
        # Field names are fixed internal keywords, never provider data.
        with self.db:
            self.db.execute('UPDATE polls SET '+','.join(k+'=?' for k in fields)+' WHERE poll_id=?',
                            [*fields.values(),self.pid])

    def requesting(self, timeout):
        self.start=self.clock()
        self.mono=self.timer()
        self.update(request_utc=iso(self.start),timeout_s=timeout,status='requesting')

    def headers(self, headers, status):
        self.http=status
        self.server=server_time(headers.get('Date'))
        self.hold,retry=policy(self.pause_until,headers,self.clock().timestamp(),status)
        self.update(http_status=status,server_utc=iso(self.server) if self.server else None,
                    daily_remaining=integer(headers,'X-Daily-Remaining'),daily_limit=integer(headers,'X-Daily-Limit'),
                    reset_epoch=integer(headers,'X-Daily-Reset'),retry_after_s=retry,pause_until_epoch=self.hold)

    def decode(self,response):
        """Read the same response once. Receipt is end of body. Parse is JSON decode completion."""
        self.headers(response.headers,getattr(response,'status',200))
        data=response.read()
        receipt=self.clock()
        self.update(receipt_utc=iso(receipt),response_bytes=len(data),status='received')
        payload=json.loads(data)
        parsed=self.clock()
        elapsed=self.timer()-self.mono
        skew=abs((parsed-self.start).total_seconds()-elapsed)>2 or not self.start<=receipt<=parsed
        if self.server:
            skew |= abs((receipt-self.server).total_seconds())>elapsed+10
        self.update(parse_utc=iso(parsed),clock_warning=int(skew),status='decoded')
        if self.job=='odds':
            with self.db:
                listings,valid,issues=inspect_payload(self.db,self.pid,payload,parsed,skew)
            self.update(listings=listings,accepted=valid,issues=issues)
        return payload

    def fetch(self,name,slot,interval,fetch,destination):
        self.pid=uuid.uuid4().hex
        self.job=name
        self.hold=0
        self.http=None
        self.mono=self.timer()
        now=self.clock()
        with self.db:
            self.db.execute('INSERT INTO polls(poll_id,job,slot,due_utc,started_utc,status) VALUES(?,?,?,?,?,?)',
                            (self.pid,name,slot,iso(dt.datetime.fromtimestamp(slot*interval,UTC)),iso(now),'started'))
        status='failed'
        error=None
        n=None
        retry='next_due_slot'
        try:
            n,h=fetch(destination,audit=self)
            status='ok' if n else 'empty'
            return n,h
        except HTTPError as exc:
            self.headers(exc.headers or {},exc.code)
            self.update(receipt_utc=iso(self.clock()))
            status='http_error'
            if name=='odds' and exc.code in (401,403):
                retry='stop_auth'
            error='HTTPError'
            raise
        except (URLError,TimeoutError,ConnectionError,HTTPException) as exc:
            timeout=isinstance(getattr(exc,'reason',exc),TimeoutError)
            status='timeout' if timeout else 'transport_error'
            error='timeout' if timeout else 'transport'
            if isinstance(exc,(ConnectionError,HTTPException)):
                raise URLError('transport') from None
            raise
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError):
            status='parse_error'
            error='decode_or_schema'
            raise ValueError('invalid provider response or local data') from None
        except Exception:
            error='unclassified_local'
            retry='stop_local'
            raise
        finally:
            if self.hold and retry=='next_due_slot':
                retry='pause_then_next_slot'
            self.update(completed_utc=iso(self.clock()),status=status,legacy_rows=n,
                        elapsed_ms=round(1000*(self.timer()-self.mono),3),error_class=error,retry_policy=retry)
