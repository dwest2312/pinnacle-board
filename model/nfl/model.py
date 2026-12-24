"""NFL model v5: every must-have on the checklist. Tuned on 2010-2022 only. 2023+ stays locked."""
import ctypes,numpy as np,pandas as pd
from scipy.optimize import minimize
L=ctypes.CDLL('./kf2.so').kf
g=pd.read_pickle('games.pkl');T_=pd.read_pickle('team.pkl').drop_duplicates(['game_id','posteam']).set_index(['game_id','posteam']);Q=pd.read_pickle('qb.pkl')
teams=sorted(set(g.a)|set(g.h));ix={t:i for i,t in enumerate(teams)};assert len(teams)==32
n=len(g);y=g.season.values;TR=(y>=2010)&(y<=2022);LOCK=y>=2023
def side(c,s):return np.array([T_[c].get((i,t),np.nan) for i,t in zip(g.game_id,g[s])],float)
X={(c,s):side(c,s) for c in('passe','rushe','to','st','plays','proe') for s in('a','h')}
sc={'a':g.away_score.values.astype(float),'h':g.home_score.values.astype(float)}
day=np.ascontiguousarray((g.date-pd.Timestamp('2009-01-01')).dt.days.values,np.int32);S=np.ascontiguousarray(y,np.int32)
A=np.ascontiguousarray(g.a.map(ix),np.int32);H=np.ascontiguousarray(g.h.map(ix),np.int32);neu=np.ascontiguousarray((g.location=='Neutral')*1.,float)
p=lambda v:np.ascontiguousarray(v).ctypes.data_as(ctypes.c_void_p)
def kf(offM,offT,ym,yt,par):
    a,b=np.zeros(n),np.zeros(n);v=[np.ascontiguousarray(q,float) for q in(offM,offT,ym,yt,par)]
    L(n,32,p(S),p(day),p(A),p(H),p(neu),*[p(q) for q in v],ctypes.c_double(22.),p(a),p(b));return a,b
act_m=sc['h']-sc['a'];act_t=sc['h']+sc['a']
# deserved points: efficiency with turnover luck softened
def signal(w,luck):
    d={}
    for s in('a','h'):
        e=1.0*X['passe',s]+1.0*X['rushe',s]+.6*np.nan_to_num(X['st',s]);e=e+luck*4.2*(X['to',s]-1.3)
        d[s]=np.where(np.isnan(e),sc[s],w*sc[s]+(1-w)*(e*.95+22.3))
    return d['h']-d['a'],d['h']+d['a']
# quarterback value in points per game above an average starter
qg=Q.groupby(['game_id','id'])[['n','e']].sum();lg=(Q.e.sum()/Q.n.sum())
# Upcoming games: never start a quarterback the live injury list rules out
import os,json,re,unicodedata
QBFLAG={}
def _nm(v):return re.sub(r'[^a-z]','',re.sub(r'\b(jr|sr|ii|iii|iv)\b','',unicodedata.normalize('NFD',str(v)).encode('ascii','ignore').decode().lower().replace('.','')))
if os.path.exists('injuries_NFL_now.json'):
    _fx={'LAR':'LA','WSH':'WAS'};_bad={(_fx.get(v[0],v[0]),_nm(v[1])) for v in json.load(open('injuries_NFL_now.json'))['players'].values() if v[2]=='QB' and v[3].lower() in('out','injured reserve','doubtful','suspension','physically unable to perform')}
    import glob;_r=pd.read_csv(sorted(glob.glob('ros_*.csv'))[-1],low_memory=False);_r=_r[_r.position=='QB'].sort_values('week').groupby('gsis_id').tail(1);_db=Q.groupby('id').db.sum()
    for i in g.index[g.home_score.isna()]:
        for s_ in('home','away'):
            t=g.at[i,'h' if s_=='home' else 'a'];nm=g.at[i,f'{s_}_qb_name']
            if not isinstance(nm,str) or (t,_nm(nm)) not in _bad:continue
            c=_r[(_r.team==t)&(_r.status=='ACT')&~_r.full_name.map(lambda v:(t,_nm(v)) in _bad)].copy();c['db']=c.gsis_id.map(_db).fillna(0);c=c.sort_values('db')
            new,nid=(c.full_name.iloc[-1],c.gsis_id.iloc[-1]) if len(c) else ('unknown backup','backup-'+t)
            g.at[i,f'{s_}_qb_id']=nid;g.at[i,f'{s_}_qb_name']=new;QBFLAG[g.game_id[i]]=f'{t}: {nm} is out, using {new}'
hq,aq=g.home_qb_id.values,g.away_qb_id.values
dft=Q.groupby('id').game_id.min().to_dict()
qn=qg.n.to_dict();qe=qg.e.to_dict()
def qbs(prior,k,decay,tk):
    """prior: new QB value/play, k: plays of prior weight, decay per week-game, tk: how fast team baseline follows its QB"""
    st={};base={};out={'a':np.zeros(n),'h':np.zeros(n)};lastS=None
    for i,(gid,a,h,qa,qh,s) in enumerate(zip(g.game_id,g.a,g.h,aq,hq,y)):
        if s!=lastS:
            for v in st.values():v[0]*=.75;v[1]*=.75
            lastS=s
        for sd,t,q in(('a',a,qa),('h',h,qh)):
            N,E=st.get(q,(0,0));v=(E+k*prior)/(N+k);b=base.get(t);out[sd][i]=0 if b is None else (v-b)*36
            base[t]=v if b is None else b+tk*(v-b)
            m=qn.get((gid,q))
            if m:
                z=st.setdefault(q,[0.,0.]);z[0]=z[0]*decay+m;z[1]=z[1]*decay+qe[gid,q]-lg*m
    return out
GR=['OT','IOL','WR','TE','RB','EDGE','IDL','LB','CB','S'];INJ=np.stack([g[f'h_{k}'].values-g[f'a_{k}'].values for k in GR],1);INJT=np.stack([g[f'h_{k}'].values+g[f'a_{k}'].values for k in GR],1)
ar,hr=g.away_rest.values,g.home_rest.values
bye=((hr>=12)*1.-(ar>=12)*1.);short=((hr<=5)*1.-(ar<=5)*1.)
import os,json
FC=os.environ.get('WEATHER','weather_NFL_now.json');NOWX=set()   # upcoming outdoor games with no forecast: total is not trustworthy
if os.path.exists(FC):
    J=json.load(open(FC))['games']
    for i in g.index[g.home_score.isna()]:
        f=J.get(g.game_id[i])
        if f is None:continue
        if f['status']=='forecast':g.loc[i,['wind','temp']]=[f['wind_mph'],f['temp_f']]
        elif f['status']=='indoors':g.loc[i,'roof']='closed'
NOWX=set(g.game_id[g.home_score.isna()&~g.roof.isin(['dome','closed'])&(g.wind.isna()|g.temp.isna())])
out=~g.roof.isin(['dome','closed']).values;wind=np.where(out,g.wind.fillna(g.wind.median()),0.);temp=np.where(out,g.temp.fillna(60),70.)
WX=np.stack([np.maximum(wind-8,0),np.maximum(35-temp,0)/10,(~out)*1.],1)
def ema(s,al=.25):
    v={};o=np.zeros(n)
    return v
def pace():
    st={};o=np.zeros(n);pr=np.zeros(n);sp={}
    for i,(a,h) in enumerate(zip(g.a,g.h)):
        o[i]=st.get(a,64)+st.get(h,64)-128;pr[i]=sp.get(a,0)+sp.get(h,0)
        for sd,t in(('a',a),('h',h)):
            if X['plays',sd][i]==X['plays',sd][i]:st[t]=.85*st.get(t,64)+.15*X['plays',sd][i]
            if X['proe',sd][i]==X['proe',sd][i]:sp[t]=.85*sp.get(t,0)+.15*X['proe',sd][i]
    return np.stack([o/10,pr*10],1)
PC=pace()
def ridge(Z,r,lam):return np.linalg.solve(Z.T@Z+np.diag(lam),Z.T@r)
