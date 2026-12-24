from model import *
import time
sg=lambda v:1/(1+np.exp(-v))
def build(z,final=False):
    F,mis=feats([sg(z[0]),np.exp(z[1]),sg(z[2]),sg(z[3]),np.exp(z[4]),np.exp(z[5]),sg(z[6])])
    kp=np.array([np.exp(z[7]),sg(z[8]),np.exp(z[9]),np.exp(z[10]),150.,300.,.8,3.,.002]);lam=sg(z[11])
    ym=(am-lam*LKm)*48/lenm;yt=(at-lam*LKt)*48/lenm
    ZM=np.column_stack([F[:,0]-F[:,1],b2[:,0]-b2[:,1],fr[:,0]-fr[:,1],LD[:,0]-LD[:,1],alt]);ZT=np.column_stack([F[:,0]+F[:,1],b2.sum(1),LD.sum(1),alt])
    mu=ZT[TR,:12].mean(0);ZT[:,:12]-=mu
    kM=np.r_[np.full(12,.02),30,30,30,30];kT=np.r_[np.full(12,.02),30,30,30]
    ZM[:,11]=0;ZT[:,11]=0;sM=ZM[TR].std(0);sT=ZT[TR].std(0);sM[11]=sT[11]=1;bm=np.zeros(16);bt=np.zeros(15)
    for _ in range(4):
        pm,pt=kf(ZM@bm,ZT@bt,ym,yt,kp);k=TR
        rm=am*48/lenm-(pm-ZM@bm);rt=at*48/lenm-(pt-ZT@bt)
        bm=np.linalg.solve((ZM[k]/sM).T@(ZM[k]/sM)+np.eye(16)*60,(ZM[k]/sM).T@rm[k])/sM;bt=np.linalg.solve((ZT[k]/sT).T@(ZT[k]/sT)+np.eye(15)*60,(ZT[k]/sT).T@rt[k])/sT
    pm,pt=kf(ZM@bm,ZT@bt,ym,yt,kp);ot=(at-at*48/lenm)[TR].mean();pt=pt+ot
    if final:return pm,pt,bm,bt,F,mis,kp,lam
    k=TR&reg;return np.mean((am-pm)[k]**2)/165+np.mean((at-pt)[k]**2)/330
