"""Restore only existing availability artifacts from an authorized local private Git checkout."""
from pathlib import Path
import subprocess,json
import pandas as pd
import sys
def restore(repo,dest=Path('data/raw/propline_history')):
    ref='d5619c75c32e500da843ee3865ced4e1f8abc505'
    path='data/raw/propline/availability/injuries_latest.json'
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args])
    dest.mkdir(exist_ok=True,parents=True)
    for sha in git('log','--format=%H',ref,'--',path).decode().splitlines():
        data=git('show',sha+':'+path)
        if pd.Timestamp(json.loads(data)['captured_utc'])>=pd.Timestamp('2026-12-22',tz='UTC'):raise ValueError('date')
        (dest/(sha+'.json')).write_bytes(data)
if __name__=='__main__':restore(sys.argv[1])
