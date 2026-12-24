"""Opening-to-closing repricing of the V2 architecture panel."""
import numpy as np,pandas as pd
from scipy import sparse
from sklearn.linear_model import Ridge,Lasso,ElasticNet
from sklearn.preprocessing import SplineTransformer, OneHotEncoder
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from catboost import CatBoostRegressor
from xgboost import XGBRegressor
from lightgbm import LGBMRegressor
from research_v2.lab import REMOVE
from research_v3.basket.internal import BLOCKS
from .study import matrix,base_mask,simple,zscore,raw,O

def study():
    s=pd.read_parquet(O/'base.parquet')
    x=matrix(s); ex=matrix(s,'extra'); x7=matrix(s,'x7')
    y=s.move_actual
    g=raw()
    w=g.poss.iloc[s.rowid].set_axis(s.index)
    assert (g.muid.iloc[s.rowid].to_numpy()==s.muid).all()
    al=pd.read_csv(O/'choices.csv').set_index('year').alpha
    ab=pd.DataFrame(index=s.index)
    adds={name:['box_'+k for k in cols] for name,cols in BLOCKS.items()}
    adds.update(dict(half=['box_h2_share_proxy'],schedule=['rest','rest_gap','busy'],home_strength=['home_strength'],
               elo=['elo','elo_gap'],conference=['conf','tourney'],distance=['campus_km','known_trip'],
               zone=['tz','known_trip'],trip=['campus_km','tz','known_trip']))
    for year in [2021,2024,2025,2026]:
        print('year',year,flush=True)
        tr=base_mask(s)&s.season.lt(year); te=s.season.eq(year)
        yt=y[tr]; z=zscore(x,tr); xe=zscore(ex,tr)
        a,b=z[tr],z[te]
        out={'zero':0.,'mean':yt.mean()}
        pen=al.loc[year]
        out['expanded']=simple(pd.concat([a,xe[tr]],axis=1),pd.concat([b,xe[te]],axis=1),yt,pen)
        recent=tr&s.season.isin(sorted(s.season[tr].unique())[-3:])
        rr=zscore(x,recent)
        out['rolling3']=simple(rr[recent],rr[te],y[recent],pen)
        z7=zscore(x7,tr)
        out['d7']=simple(z7[tr],z7[te],yt,pen)
        if year>=2024:
            for label,fields in {**REMOVE,'opening_gap':'simple_gap pace_adjusted_gap','vintage':'no_vintage'}.items():
                remove=fields.split()
                if label in ['tempo','adjusted','environment']:remove+=['pace_adjusted_gap','simple_gap']
                use=a.columns.difference(remove)
                ab.loc[te,'retain_'+label]=simple(a[use],b[use],yt,pen)
            for label,cols in adds.items():
                ab.loc[te,'add_'+label]=simple(pd.concat([a,xe.loc[tr,cols]],axis=1),
                                                pd.concat([b,xe.loc[te,cols]],axis=1),yt,pen)
        for key,reg in [('lasso',Lasso(alpha=.015,max_iter=5000)),('elastic',ElasticNet(alpha=.03,l1_ratio=.5,max_iter=5000)),
            ('xgb',XGBRegressor(n_estimators=90,max_depth=3,learning_rate=.04,min_child_weight=100,
                                reg_lambda=20,subsample=.85,n_jobs=1,random_state=17)),
            ('lgb',LGBMRegressor(n_estimators=90,num_leaves=7,min_child_samples=150,learning_rate=.04,
                                reg_lambda=20,verbose=-1,n_jobs=1,random_state=17)),
            ('cat',CatBoostRegressor(iterations=110,depth=4,learning_rate=.04,l2_leaf_reg=20,thread_count=1,
                                verbose=False,allow_writing_files=False,random_seed=17))]:
            out[key]=reg.fit(a,yt).predict(b)
        spl=SplineTransformer(n_knots=4,degree=2,include_bias=False)
        out['additive']=simple(spl.fit_transform(a),spl.transform(b),yt,.015)
        enc=OneHotEncoder(handle_unknown='ignore').fit(pd.concat([s.team1[tr],s.team2[tr]]).to_numpy()[:,None])
        def mix(r,mask):
            t=sum(enc.transform(s.loc[mask,c].to_numpy()[:,None]) for c in ['team1','team2'])
            return sparse.hstack([sparse.csr_matrix(r.to_numpy())/np.sqrt(pen*len(a)),t/10],format='csr')
        out['hierarchical']=Ridge(alpha=1,solver='lsqr',tol=1e-7).fit(mix(a,tr),yt).predict(mix(b,te))
        for quant in (.1,.5,.9):
            reg=HistGradientBoostingRegressor(loss='quantile',quantile=quant,max_iter=55,
                learning_rate=.05,max_leaf_nodes=7,min_samples_leaf=140,early_stopping=False,random_state=17)
            out['q'+str(int(100*quant))]=reg.fit(a,yt).predict(b)
        basketball=a.columns.difference(['opener','simple_gap','pace_adjusted_gap'])
        # Two premarket decompositions trained on historical closing totals only.
        tr2=tr&w.between(40,125)
        pp=simple(z.loc[tr2,basketball],b[basketball],w[tr2],.01)
        ppp=simple(z.loc[tr2,basketball],b[basketball],s.close_total[tr2]/w[tr2],.01)
        out['possessions']=pp*ppp-s.open_total[te]
        out['standalone']=simple(a[basketball],b[basketball],s.close_total[tr],.01)-s.open_total[te]
        out['blend']=(s.core[te].to_numpy()+out['elastic']+out['cat'])/3
        for k,v in out.items():s.loc[te,k]=np.asarray(v)
        cols=['core','elastic','cat','lgb','xgb','standalone']
        old=tr&s[cols].notna().all(axis=1)
        if old.any():s.loc[te,'stack']=simple(s.loc[old,cols],s.loc[te,cols],y[old],.1)
    keep=s.season.ge(2024)
    s[keep].to_parquet(O/'families.parquet',index=False)
    ab[keep].to_parquet(O/'ablation_preds.parquet',index=False)

if __name__=='__main__':
    with threadpool_limits(limits=1):study()
