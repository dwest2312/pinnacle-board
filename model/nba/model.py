"""NBA model v5. Tuned on 2010-11 through 2021-22 only. 2022-23 onward stays locked."""
import ctypes,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
from scipy.optimize import minimize,lsq_linear
KF=ctypes.CDLL('./kf2.so').kf;FT=ctypes.CDLL('./feat.so').feats
import os
g=pd.read_pickle('g.pkl');d=pd.read_pickle('d.pkl');d['prob']=(~d.out).astype(float);UP=os.environ.get('UPCOMING')
if UP:u=pd.read_pickle(UP);g=pd.concat([g,u[0]],ignore_index=True);d=pd.concat([d,u[1]],ignore_index=True)
d=d[d.athlete_id.notna()];n=len(g)
teams=sorted(set(g.a)|set(g.h));ix={t:i for i,t in enumerate(teams)};assert len(teams)==30
gi={k:i for i,k in enumerate(g.game_id)};d['g']=d.game_id.map(gi);d['s']=(d.team.values==g.a.values[d.g.values]).astype(int);d=d.sort_values(['g','s'],kind='stable').reset_index(drop=True)
pc,pu=pd.factorize(d.athlete_id);key=d.g.values*2+d.s.values
gs=np.searchsorted(key,np.arange(2*n),'left').astype(np.int32);ge=np.searchsorted(key,np.arange(2*n),'right').astype(np.int32)
SC='points field_goals_attempted free_throws_attempted three_point_field_goals_attempted offensive_rebounds defensive_rebounds assists steals blocks turnovers fouls plus_minus'.split()
st=np.array(d[SC].fillna(0).values,float,order="C");mn=np.array(d.minutes.values,float);av=np.array(~d.out.values.astype(bool),np.uint8);PR=np.array(d.prob.values,float)
bad=((ge-gs)<8).any(1) if (ge-gs).ndim>1 else ((ge-gs).reshape(n,2)<8).any(1)
y=g.season.values;TR=(y>=2012)&(y<=2022)&~bad;reg=g.st.values==2
low=(d.season<=2022)&(d.minutes>0);z=d[low].groupby('athlete_id')[SC+['minutes']].sum();z=z[z.minutes<900];repl=np.ascontiguousarray(z[SC].sum().values/z.minutes.sum(),float)
S=np.ascontiguousarray(y,np.int32);day=np.ascontiguousarray((g.date-pd.Timestamp('2009-01-01')).dt.days.values,np.int32);P=np.ascontiguousarray(pc,np.int32)
A=np.ascontiguousarray(g.a.map(ix),np.int32);H=np.ascontiguousarray(g.h.map(ix),np.int32);neu=np.ascontiguousarray(g.neutral.values,float)
p=lambda v:v.ctypes.data_as(ctypes.c_void_p)
QS,QE=gs,ge
# honest pregame lists (seasons 2022 on), appended after the real rows so they never feed player history
N0=len(d);PGS,PGE=gs.copy(),ge.copy()
if os.path.exists('pre.pkl'):
    _q=pd.read_pickle('pre.pkl');_q['g']=_q.game_id.map(gi);_q=_q[_q.g.notna()];_q['s']=(_q.team.values==g.a.values[_q.g.astype(int).values]).astype(int);_q['k']=_q.g.astype(int)*2+_q.s;_q=_q.sort_values('k',kind='stable')
    _id={u:i for i,u in enumerate(pu)};_c=np.array([_id[u] for u in _q.athlete_id],np.int32);_k=_q.k.values;m_=len(_q)
    P=np.ascontiguousarray(np.r_[P,_c],np.int32);mn=np.r_[mn,np.zeros(m_)];av=np.r_[av,np.zeros(m_,np.uint8)];PR=np.r_[PR,_q.prob.values];st=np.ascontiguousarray(np.vstack([st,np.zeros((m_,st.shape[1]))]))
    for t_ in np.unique(_k):
        a_,b_=np.searchsorted(_k,t_,'left'),np.searchsorted(_k,t_,'right')
        if b_-a_>=8:PGS[t_],PGE[t_]=N0+a_,N0+b_
BADF=np.array([19.64,16.33,4.36,5.03,2.19,6.39,4.25,1.51,.98,2.69,4.3,-2.28])
# prev-game player list: nothing about tonight's box score
last_={};PS,PE=gs.copy(),ge.copy()
for i_,(a_,h_,s_) in enumerate(zip(g.a,g.h,y)):
    for q_,t_ in((0,h_),(1,a_)):
        j_=last_.get((t_,s_));last_[(t_,s_)]=2*i_+q_
        if j_ is not None and ge[j_]-gs[j_]>=8:PS[2*i_+q_],PE[2*i_+q_]=gs[j_],ge[j_]
def feats(par):
    F=np.zeros((2*n,12));mis=np.zeros(2*n);v=np.ascontiguousarray(par,float)
    FT(n,len(pu),p(gs),p(ge),p(QS),p(QE),p(S),p(day),p(P),p(mn),p(av),p(PR),p(st),p(v),p(repl),p(F),p(mis));F=F.reshape(n,2,12)*48;F[bad]=BADF;return F,mis.reshape(n,2)
def kf(oM,oT,ym,yt,par):
    a,b=np.zeros(n),np.zeros(n);v=[np.ascontiguousarray(q,float) for q in(oM,oT,ym,yt,par)]
    KF(n,30,p(S),p(day),p(A),p(H),p(neu),*[p(q) for q in v],ctypes.c_double(100.),p(a),p(b));return a,b
assert pc.min()>=0;print('games without a usable player list',int(bad.sum()))
am=np.array(g.sh-g.sa,float);at=np.array(g.sh+g.sa,float)
lenm=np.round(np.bincount(d.g,weights=d.minutes,minlength=n)/10/ .5)*.5;lenm=np.where(lenm<50,48,np.round((lenm-48)/5)*5+48)
# rest and schedule
last={};r3={};RS=np.zeros((n,2));LD=np.zeros((n,2))
for i,(D,a,h,s) in enumerate(zip(day,g.a,g.h,y)):
    for q,t in((0,h),(1,a)):
        L=[x for x in last.get((t,s),[]) if D-x<=7];RS[i,q]=D-L[-1] if L else 9;LD[i,q]=sum(D-x<=5 for x in L)
    for t in(a,h):last.setdefault((t,s),[]).append(D)
b2=(RS==1)*1.;fr=(RS>=3)*1.
# shooting luck: three-point and free-throw makes beyond a slow-moving team average
def luck():
    e={};o=np.zeros((n,2));lg3=.36;lgf=.76
    for i,r in enumerate(g[['season','h','a','h_p3m','h_p3a','a_p3m','a_p3a','h_ftm','h_fta','a_ftm','a_fta']].itertuples(index=False)):
        for q,(t,m3,a3,mf,af) in enumerate(((r.h,r.h_p3m,r.h_p3a,r.h_ftm,r.h_fta),(r.a,r.a_p3m,r.a_p3a,r.a_ftm,r.a_fta))):
            u=e.get(t,[lg3*600,600,lgf*400,400])
            if a3==a3 and af==af:
                o[i,q]=3*(m3-a3*u[0]/u[1])+(mf-af*u[2]/u[3]);e[t]=[u[0]*.97+m3,u[1]*.97+a3,u[2]*.97+mf,u[3]*.97+af]
    return o
LK=luck();LKm=np.nan_to_num(LK[:,0]-LK[:,1]);LKt=np.nan_to_num(LK.sum(1))
alt=((g.h.isin(['DEN','UTA'])).values*1.)*(1-g.neutral.values)
def solve(Z,r,lam,lo,hi):return lsq_linear(np.vstack([Z,np.diag(np.sqrt(lam))]),np.r_[r,np.zeros(len(lam))],(np.array(lo)-1e-9,np.array(hi)+1e-9)).x
