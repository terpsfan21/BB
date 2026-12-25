import json,sqlite3,pytest
from pathlib import Path
from time import perf_counter_ns
import pandas as pd
from .shadow import Rehearsal,from_snapshot
from .collector.telemetry import SCHEMA

def at(x):
    return '2026-02-06T14:'+x+'Z'
def init(path):
    file=Path('work4/pregame/example_state.json')
    if not file.exists():pytest.skip('run pregame.replay first')
    state=json.loads(file.read_text())
    g=state['game_id']
    x={'7':dict(game_id=g,verified=at('00:01'),away='a',home='b',verified_ids=True)}
    t=json.loads(Path('work4/distribution.json').read_text())
    j=Rehearsal(path,t)
    j.fixture(g,state['tip_utc'],'2026-02-06T12:00:00Z')
    j.prepare(state,at('00:04'))
    return j,g,x
def obs(n=2,**fields):
    a=at(f'0{n}:00')
    q=dict(poll_id=str(n),pl_event='7',book='DraftKings',market='total',
        away='a',home='b',commence_utc='2026-02-08T00:00:00Z',
        point=136.5,point2=136.5,price1=-110,price2=-110,valid=1,suspended=0,
        request_utc=a,receipt_utc=a,parse_utc=a,completed_utc=a,book_ts_utc=a)
    return {**q,**fields}
def poll(n,**kw):
    return dict(poll_id=str(n),status='ok',clock_warning=0,
        receipt_utc=at(f'0{n}:00'),**kw)
def bracket(j,x):
    j.consume(poll(0,absent=['7|DraftKings']),[],x,at('00:01'))

@pytest.mark.parametrize('override,why',[
    ({},None),({'suspended':1},'unsafe_listing'),({'valid':0},'unsafe_listing'),
    ({'point2':134},'terms'),({'book_ts_utc':'2026-02-06T13:57:00Z'},'stale'),
    ({'home':'c'},'identity_or_schedule'),({'publication_utc':at('00:02')},'no_prior_state'),
    ({'price2':0},'terms'),({'parse_utc':at('03:02')},'clock_order')])
def test_never_replace(tmp_path,override,why):
    p=tmp_path/'dev'
    j,g,x=init(p);bracket(j,x)
    j.consume(poll(2),[obs(**override)],x,at('02:01'))
    v=j.get('first',g+'|DraftKings')
    assert v['reason']==why
    if why is None:
        assert abs(v['expected_movement']+.19045)<.0001
        assert v['basis']=='first_observation_only'
        assert 0<v['diagnostic_only']['abs2']<1
    else:assert 'estimated_close' not in v
    a=j.verify()
    j.db.close();j=Rehearsal(p,j.tables)
    assert a==j.verify()
    j.consume(poll(2),[obs(**override)],x,at('02:01'))
    j.consume(poll(3),[obs(3)],x,at('03:01'))
    j.finalize_missing('2026-02-08T00:01:00Z')
    assert j.get('first',g+'|DraftKings')==v and j.health()['pending']==0 and j.health()['follow']==1
    with pytest.raises(sqlite3.IntegrityError):j.db.execute('delete from log')
    with pytest.raises(ValueError):j.verify(a)
    with pytest.raises(ValueError):Rehearsal(p,{})
def test_no_retrofit(tmp_path):
    j,g,x=init(tmp_path/'dev')
    j.consume(poll(2),[obs()],{},at('02:01'))
    j.consume(poll(3),[obs(3)],x,at('03:01'))
    assert j.get('first',g+'|DraftKings')['reason']=='missed_link_or_late'
def test_disallow_unbracketed(tmp_path):
    j,g,x=init(tmp_path/'dev')
    j.consume(poll(2),[obs()],x,at('02:01'))
    assert j.get('first',g+'|DraftKings')['reason']=='unbracketed'
def test_integration(tmp_path):
    j,g,x=init(tmp_path/'journal')
    p=tmp_path/'snap';db=sqlite3.connect(p);db.executescript(SCHEMA)
    for n in [1,2]:
        t=at('00:00' if n==1 else '02:00')
        db.execute("insert into polls(poll_id,job,status,clock_warning,request_utc,receipt_utc,parse_utc,completed_utc) values(?,'odds','ok',0,?,?,?,?)",(str(n),t,t,t,t))
    db.execute("insert into rejects values ('1','7','DraftKings','total','missing_market',null)")
    items=[r[1] for r in db.execute('pragma table_info(quotes)')]
    db.execute('insert into quotes values('+','.join('?'*len(items))+')',[obs().get(k) for k in items])
    db.commit();db.close()
    assert from_snapshot(p,j,x)['first']==1
    assert from_snapshot(p,j,x)['abstained']==0
    assert j.get('first',g+'|DraftKings')['reason'] is None

def benchmark():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        out=[]
        for i in range(40):
            j,g,x=init(Path(tmp)/str(i))
            t=perf_counter_ns();bracket(j,x);a=perf_counter_ns()
            j.consume(poll(2),[obs()],x,at('02:01'));b=perf_counter_ns()
            assert j.get('first',g+'|DraftKings')['reason'] is None
            j.verify();c=perf_counter_ns()
            out.append(dict(trial=i,absent_ms=(a-t)/1e6,first_commit_ms=(b-a)/1e6,verify_ms=(c-b)/1e6))
            j.db.close()
        pd.DataFrame(out).to_csv('work4/rehearsal.csv',index=False)
if __name__=='__main__':benchmark()

@pytest.mark.parametrize('strike,change,expected',[
    (126.5,{},'retained'),(126.5,{'price2':-115},'retained'),
    (126.5,{'price1':-115},'changed'),(150.5,{'price2':-115},'changed'),
    (150.5,{'price1':-115},'retained'),(126.5,{'point':127,'point2':127},'changed'),
    (126.5,{'suspended':1},'suspended'),(126.5,{'valid':0},'unresolved'),
    (126.5,{'away':'different'},'unresolved'),(126.5,None,'unresolved')])
def test_retention_restart_and_close(tmp_path,strike,change,expected):
    p=tmp_path/'db'
    j,g,x=init(p)
    bracket(j,x)
    k=g+'|DraftKings'
    terms=dict(point=strike,point2=strike)
    j.consume(poll(2),[obs(**terms)],x,at('02:01'))
    assert j.get('first',k)['action']=='track'
    j.consume(poll(3),[obs(3,**terms)],x,at('03:01'))
    assert not j.get('retention',k)
    j.db.close()
    j=Rehearsal(p,j.tables)
    q=[] if change is None else [obs(4,**{**terms,**change})]
    j.consume(poll(4),q,x,at('04:01'))
    j.consume(poll(5),[obs(5,**terms)],x,at('05:01'))
    assert j.get('retention',k)['status']==expected
    assert j.get('retention',k)['paper_units']==int(expected=='retained')
    assert j.get('retention',k)['stake']==0
    final='2026-02-07T23:58:00Z'
    z=obs(6,**{a:final for a in ['request_utc','receipt_utc','parse_utc','completed_utc','book_ts_utc']})
    j.consume({**poll(6),'receipt_utc':final},[z],x,final)
    j.finalize_missing('2026-02-08T00:01:00Z')
    assert j.get('close',k)['poll_id']=='6'
    a=j.verify()
    j.finalize_missing('2026-02-08T00:03:00Z')
    assert j.verify(a)==a and j.health()['pending']==0
    assert not {'roi','profit','accuracy','price','clv'} & j.health().keys()


def test_first_duplicate_and_retry(tmp_path):
    j,g,x=init(tmp_path/'db')
    bracket(j,x)
    j.consume(poll(2),[obs(),obs()],x,at('02:01'))
    assert j.get('first',g+'|DraftKings')['reason']=='unsafe_listing'
    with pytest.raises(ValueError,match='conflicting'):
        j.consume(poll(2),[obs()],x,at('02:01'))


def test_gap_and_missing_close(tmp_path):
    j,g,x=init(tmp_path/'db')
    bracket(j,x)
    q=dict(point=126.5,point2=126.5)
    j.consume(poll(2),[obs(**q)],x,at('02:01'))
    j.consume(poll(5),[obs(5,**q)],x,at('05:01'))
    j.finalize_missing('2026-02-08T00:01:00Z')
    assert j.get('retention',g+'|DraftKings')['status']=='unresolved'
    assert j.health()['missing_closes']==1


def test_pass_and_bad_previous_interval(tmp_path):
    j,g,x=init(tmp_path/'db')
    j.consume(poll(1,absent=['7|DraftKings']),[],x,at('01:01'))
    j.consume(poll(2),[obs()],x,at('02:01'))
    assert j.get('first',g+'|DraftKings')['reason']=='unbracketed'
    j,g,x=init(tmp_path/'db2')
    bracket(j,x)
    j.consume(poll(2),[obs()],x,at('02:01'))
    assert j.get('first',g+'|DraftKings')['action']=='pass'
    j.finalize_missing('2026-02-08T00:01:00Z')
    assert not j.get('retention',g+'|DraftKings')

