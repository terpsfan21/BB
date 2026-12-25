"""Run in the existing service context. Never polls, writes, obtains a lock or prints secrets."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys


def lock_status(file, table=Path('/proc/locks')):
    # Flock evidence in this kernel namespace only. Do not acquire even a temporary lock.
    try:
        info=file.stat()
        key=(os.major(info.st_dev),os.minor(info.st_dev),info.st_ino)
        for line in table.read_text().splitlines():
            cols=line.split()
            if len(cols)<6 or cols[1]!='FLOCK' or cols[3]!='WRITE':continue
            major,minor,inode=cols[5].split(':')
            if (int(major,16),int(minor,16),int(inode))==key:
                return 'held_here'
        return 'not_observed_here'
    except (OSError,ValueError):
        return 'unknown'


def inspect(root, now):
    state={}
    try:
        state=json.loads((root/'collector_state.json').read_text())
        if not isinstance(state,dict):state={}
    except (OSError,ValueError):
        pass
    age=last=None
    try:
        with (root/'quote_polls.txt').open('rb') as stream:
            stream.seek(max(0,os.fstat(stream.fileno()).st_size-256))
            t=datetime.fromisoformat(stream.read().splitlines()[-1].decode().strip())
            if t.utcoffset() is not None:
                last=t.astimezone(timezone.utc).isoformat()
                age=round((now-t).total_seconds(),2)
    except (OSError,ValueError,IndexError,OverflowError):
        pass
    pause=state.get('pause_until')
    return dict(checked=now.isoformat(),last_poll=last,seconds_since_poll=age,
                recent=age is not None and 0<=age<=240,
                local_lock=lock_status(root/'collector.lock'),
                service_environment_key_present=bool(os.environ.get('PROPLINE_API_KEY')),
                persisted_odds_slot=type(state.get('odds_slot')) is int,
                paused=pause>now.timestamp() if type(pause) in (float,int) else None,
                billing_cap='requires independent verification',activation=False)


if __name__=='__main__':
    root=Path(sys.argv[1]) if len(sys.argv)>1 else Path('data/raw/propline')
    print(json.dumps(inspect(root,datetime.now(timezone.utc)),indent=2))

