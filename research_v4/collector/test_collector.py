"""All sockets replaced with in-memory responses. Never starts the poller."""
from datetime import timedelta
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from .adapter import stamp, iso
from .backup import verify, snapshot
from .health import report
from .telemetry import Audit


NOW=stamp('2031-01-01T00:00:00Z')
SLOT=int(NOW.timestamp())//120


def payload():
    e=dict(id='fixture',away_team_key='A',home_team_key='B',away_team='A',home_team='B',
           commence_time=iso(NOW+timedelta(hours=2)))
    def market(key,sides):
        return dict(line_type='main',key=key,last_update=iso(NOW),outcomes=sides)
    e['bookmakers']=[dict(key='draftkings',markets=[
        market('totals',[dict(name='Over',point=144,price=-110),dict(name='Under',point=144,price=-110)]),
        market('spreads',[dict(side='home',point=-2,price=-110),dict(side='away',point=2,price=-110)]),
        market('h2h',[dict(name='B',price=-150),dict(name='A',price=130)])])]
    return [e]


def response(events,headers=None):
    r=io.BytesIO(events if isinstance(events,bytes) else json.dumps(events).encode())
    r.headers=headers or {'X-Daily-Remaining':'899','X-Daily-Limit':'1000','X-Test-Secret':'never-log'}
    r.status=200
    return r


def pause(headers,now,status):
    if int(headers.get('X-Daily-Remaining',999))<=40:
        return now+3600
    return now+120 if status==429 else 0


class Collector(unittest.TestCase):
    def setUp(self):
        self.t=TemporaryDirectory()
        self.base=Path(self.t.name)
        self.audit=Audit(self.base/'private',pause,lambda:NOW,lambda:0.0)
        self.db=self.audit.db

    def tearDown(self):
        self.audit.close()
        self.t.cleanup()

    def fetch(self,source,slot=SLOT,headers=None):
        def fake(directory,audit):
            audit.requesting(45)
            if isinstance(source,BaseException):
                raise source
            r=response(source,headers)
            return len(audit.decode(r)),r.headers
        return self.audit.fetch('odds',slot,120,fake,self.base)

    def test_observations_and_secret_allowlist(self):
        self.fetch(payload())
        data=self.db.execute('SELECT market,point,price1,price2,point2,valid,poll_status FROM observations').fetchall()
        self.assertEqual(data,[('total',144,-110,-110,144,1,'ok'),('spread',-2,-110,-110,2,1,'ok'),
                               ('moneyline',0,-150,130,0,1,'ok')])
        stamps=self.db.execute('SELECT request_utc,receipt_utc,parse_utc,completed_utc FROM polls').fetchone()
        self.assertEqual(stamps,(iso(NOW),)*4)
        self.assertNotIn('never-log',' '.join(self.db.iterdump()))
        self.assertEqual(3,self.db.execute("SELECT COUNT(*) FROM rejects WHERE reason='missing_book'").fetchone()[0])

    def test_first_total_suspended_cannot_be_replaced(self):
        p=payload()
        p[0]['bookmakers'][0]['markets'][0]['suspended_at']=iso(NOW)
        self.fetch(p)
        self.fetch(payload(),SLOT+1)
        self.assertEqual([(1,0),(0,1)],self.db.execute(
            "SELECT suspended,valid FROM quotes WHERE market='total' ORDER BY rowid").fetchall())

    def test_duplicate_strikes_and_missing(self):
        p=payload()
        menus=p[0]['bookmakers'][0]['markets']
        menus[0]['outcomes'][1]['point']=145
        menus[1]['outcomes'][1]['point']=3
        menus[2]=menus[0]
        self.fetch(p)
        self.assertEqual(0,self.db.execute('SELECT SUM(valid) FROM quotes').fetchone()[0])
        reasons={x[0] for x in self.db.execute('SELECT reason FROM rejects')}
        self.assertTrue({'missing_market','duplicate_main','strike_mismatch'}<=reasons)
        self.fetch([],SLOT+1)
        self.assertEqual(1,self.db.execute("SELECT COUNT(*) FROM rejects WHERE reason='missing_event'").fetchone()[0])

    def test_sides_and_clocks(self):
        p=payload()
        self.fetch(p)
        menus=p[0]['bookmakers'][0]['markets']
        menus[0]['outcomes'][0]['price']=-105
        menus[1]['last_update']=iso(NOW+timedelta(seconds=1))
        menus[2]['last_update']=iso(NOW-timedelta(minutes=5))
        menus[2]['outcomes'].pop()
        self.fetch(p,SLOT+1)
        reasons={x[0] for x in self.db.execute('SELECT reason FROM rejects')}
        self.assertTrue({'provider_tie_changed','provider_future','stale','provider_reversal',
                         'missing_or_ambiguous_side','invalid_price'}<=reasons)
        self.fetch(payload(),SLOT+2,{'Date':'Mon, 01 Jan 2024 12:00:00 GMT'})
        self.assertEqual((1,0),self.db.execute('SELECT clock_warning,accepted FROM polls ORDER BY rowid DESC').fetchone())

    def test_failure_accounting_and_pause(self):
        cases=[(TimeoutError(),TimeoutError,'timeout'),(URLError('never-log'),URLError,'transport_error'),
               (b'{',ValueError,'parse_error'),(HTTPError('never-log',429,'never-log',{'Retry-After':'301'},None),HTTPError,'http_error')]
        for i,(exc,kind,state) in enumerate(cases):
            with self.assertRaises(kind):
                self.fetch(exc,SLOT+i)
            self.assertEqual(self.db.execute('SELECT status FROM polls ORDER BY rowid DESC').fetchone()[0],state)
        self.assertEqual(self.audit.hold,NOW.timestamp()+301)
        self.assertNotIn('never-log',' '.join(self.db.iterdump()))
        with self.assertRaises(ValueError):
            self.fetch(b'{',SLOT+4,{'X-Daily-Remaining':'39'})
        self.assertGreater(self.audit.hold,NOW.timestamp())

    def test_health_and_backup(self):
        self.fetch(payload())
        self.fetch(payload())
        self.fetch([],SLOT+2)
        results=report(self.db,'odds',NOW,NOW+timedelta(minutes=8))
        self.assertEqual(2,results['counts']['no_attempt_unknown'])
        self.assertEqual(1,results['counts']['duplicate_slot_excess'])
        self.assertEqual(.5,results['heartbeat_ratio'])
        self.assertEqual(.25,results['usable_ratio'])
        out=self.base/'copy.db'
        info=snapshot(self.audit.path,out)
        self.assertEqual(info,verify(out,info['sha256']))
        with self.assertRaises(FileExistsError):
            snapshot(self.audit.path,out)
        with out.open('ab') as stream:
            stream.write(b'corrupt')
        with self.assertRaises(ValueError):
            verify(out,info['sha256'])

    @unittest.skipUnless(Path('src/export_hub.py').is_file() and shutil.which('git'),'requires local base checkout and git')
    def test_patch_with_actual_legacy_parsers(self):
        # A disposable source copy only. No attempt to schedule, start or run the service.
        files=('export_hub','player_availability','poll_propline')
        src=self.base/'src'
        src.mkdir()
        for module in files:
            shutil.copyfile(Path('src')/(module+'.py'),src/(module+'.py'))
        if 'CBB_AUDIT_V4' not in (src/'poll_propline.py').read_text():  # src has carried the patch since 2026-12-25
            subprocess.run(['git','apply',str(Path(__file__).resolve().with_name('integration.patch'))],cwd=self.base,check=True)
        for path in src.glob('*.py'):
            compile(path.read_text(),path.name,'exec')
        def imported(name):
            spec=importlib.util.spec_from_file_location('fixture_'+name,src/(name+'.py'))
            m=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
        with patch.object(sys,'path',[str(Path('src').resolve()),*sys.path]),patch.dict(os.environ,PROPLINE_API_KEY='fixture'), \
             patch('urllib.request.urlopen',side_effect=[response(payload()),response({'players':[]})]) as opener:
            export=imported('export_hub')
            injuries=imported('player_availability')
            export.utc_now=lambda:'2031-01-01T00:00:00Z'
            export.PL_DIR=str(self.base)
            self.assertEqual(3,self.audit.fetch('odds',SLOT,120,export.fetch_propline,self.base/'daily')[0])
            self.assertEqual(0,self.audit.fetch('injuries',SLOT//7,900,injuries.fetch_availability,self.base/'availability')[0])
            self.assertEqual(2,opener.call_count)
            self.assertEqual(3,self.db.execute('SELECT COUNT(*) FROM quotes').fetchone()[0])
            self.assertEqual(1,len((self.base/'quote_polls.txt').read_text().splitlines()))
