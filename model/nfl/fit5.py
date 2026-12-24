from model import *
import json,time
from scipy.optimize import lsq_linear
INF=np.inf
def bounded(Z,r,lam,lo,hi):
    return lsq_linear(np.vstack([Z,np.diag(np.sqrt(lam))]),np.r_[r,np.zeros(len(lam))],(np.array(lo)-1e-9,np.array(hi)+1e-9)).x
pos=[0,2,3,4,5,7,8]
def build(z,final=False):
    kp=np.array([np.exp(z[0]),1/(1+np.exp(-z[1])),np.exp(z[2]),.004,160.,165.,.6,.5,.0005]);w=1/(1+np.exp(-z[3]));luck=1/(1+np.exp(-z[4]))
    qb=qbs(z[5],np.exp(z[6]),1/(1+np.exp(-z[7])),1/(1+np.exp(-z[8])))
    ym,yt=signal(w,luck)
    qm=qb['h']-qb['a'];qt=qb['h']+qb['a']
    ZM=np.column_stack([qm,bye,short,INJ]);ZT=np.column_stack([qt,WX,PC,INJT[:,:5],INJT[:,5:]])
    bm=np.zeros(ZM.shape[1]);bt=np.zeros(ZT.shape[1]);bm[0]=.8;bt[0]=.5
    for _ in range(3):   # alternate team ratings with game effects, training seasons only
        pm,pt=kf(ZM@bm,ZT@bt,ym,yt,kp)
        rm=act_m-(pm-ZM@bm);rt=act_t-(pt-ZT@bt);k=TR&~np.isnan(rm)
        bm=bounded(ZM[k],rm[k],np.r_[1,40,40,np.full(10,60)],[0,0,-3]+[-INF]*10,[3,3,3]+[0]*10);bt=bounded(ZT[k],rt[k],np.r_[1,50,5,20,10,10,np.full(10,60)],[0,-3,-3,-5,-3,-3]+[-INF]*5+[0]*5,[3,0,0,5,3,3]+[0]*5+[INF]*5)
    pm,pt=kf(ZM@bm,ZT@bt,ym,yt,kp)
    if final:return pm,pt,bm,bt,kp,w,luck,qb
    k=TR&~np.isnan(act_m);return np.mean((act_m-pm)[k]**2)/165+np.mean((act_t-pt)[k]**2)/180
