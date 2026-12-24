"""Pregame NFL features. Everything for a game uses only earlier games."""
import pandas as pd,numpy as np,warnings;warnings.filterwarnings('ignore')
fx={'OAK':'LV','SD':'LAC','STL':'LA','LAR':'LA','JAC':'JAX','ARZ':'ARI','BLT':'BAL','CLV':'CLE','HST':'HOU','SL':'LA'}
import glob
YE=max(int(f[4:8]) for f in glob.glob('pbp_*.parquet'))+1
g=pd.read_csv('games.csv',low_memory=False);g=g[(g.season>=2009)&(g.season<YE)].copy()
g['a']=g.away_team.replace(fx);g['h']=g.home_team.replace(fx);g['date']=pd.to_datetime(g.gameday);g=g.sort_values(['date','game_id']).reset_index(drop=True)
C=['game_id','posteam','defteam','epa','qb_epa','success','pass','rush','id','qb_dropback','qb_kneel','qb_spike','special','fumble_lost','interception','wp','play','season','week','xpass','half_seconds_remaining']
T=[];Q=[]
for y in range(2009,YE):
    p=pd.read_parquet(f'pbp_{y}.parquet',columns=C);p['posteam']=p.posteam.replace(fx);p['defteam']=p.defteam.replace(fx)
    s=p[((p['pass']==1)|(p['rush']==1))&p.epa.notna()&p.posteam.notna()&(p.qb_kneel!=1)&(p.qb_spike!=1)].copy()
    s['to']=((s.fumble_lost==1)|(s.interception==1)).astype(float)
    s['w']=np.where((s.wp<.03)|(s.wp>.97),.35,1.)            # garbage time counts less
    s['ce']=s.epa.clip(-4.5,4.5)*s.w                            # cap single-play swings
    s['ps']=np.where(s['pass']==1,s.ce,0);s['rs']=np.where(s['rush']==1,s.ce,0);s['sw']=s.success*s.w
    s['neu']=((s.wp>.2)&(s.wp<.8)&(s.half_seconds_remaining>120)).astype(float);s['proe']=np.where(s.neu==1,(s['pass']-s.xpass),np.nan)
    t=s.groupby(['game_id','posteam']).agg(plays=('epa','size'),w=('w','sum'),passe=('ps','sum'),rushe=('rs','sum'),succ=('sw','sum'),to=('to','sum'),raw=('epa','sum'),proe=('proe','mean')).reset_index()
    st=p[(p.special==1)&p.epa.notna()&p.posteam.notna()].groupby(['game_id','posteam']).epa.sum().rename('st').reset_index()
    T.append(t.merge(st,how='left',on=['game_id','posteam']))
    q=s[s.id.notna()].groupby(['game_id','posteam','defteam','id']).agg(n=('qb_epa','size'),e=('qb_epa',lambda v:v.clip(-4.5,4.5).sum()),db=('qb_dropback','sum')).reset_index();Q.append(q[q.db>=3])
T=pd.concat(T);Q=pd.concat(Q)
T.to_pickle('team.pkl');Q.to_pickle('qb.pkl')
# injuries weighted by recent snap share
GR={'T':'OT','G':'IOL','C':'IOL','OL':'IOL','OT':'OT','OG':'IOL','WR':'WR','TE':'TE','RB':'RB','FB':'RB','HB':'RB','DE':'EDGE','OLB':'EDGE','EDGE':'EDGE','DT':'IDL','NT':'IDL','DL':'IDL','LB':'LB','ILB':'LB','MLB':'LB','CB':'CB','DB':'CB','S':'S','FS':'S','SS':'S'}
groups=['OT','IOL','WR','TE','RB','EDGE','IDL','LB','CB','S']
snap=[];inj=[];ros=[]
for y in range(2009,YE):
    r=pd.read_csv(f'ros_{y}.csv',low_memory=False,usecols=lambda c:c in('season','week','team','gsis_id','pfr_id','position','depth_chart_position'));ros.append(r[['gsis_id','pfr_id']].dropna().drop_duplicates())
    inj.append(pd.read_csv(f'inj_{y}.csv',low_memory=False))
    if y>=2013:snap.append(pd.read_csv(f'snap_{y}.csv',low_memory=False))
ids=pd.concat(ros).drop_duplicates('pfr_id').set_index('pfr_id').gsis_id
s=pd.concat(snap);s['pid']=s.pfr_player_id.map(ids);s['team']=s.team.replace(fx);s['pct']=s[['offense_pct','defense_pct']].max(axis=1);s['gr']=s.position.map(GR);print('snap players matched',s[s.pct>.3].pid.notna().mean().round(3))
s=s[s.pid.notna()&s.gr.notna()]
i=pd.concat(inj);i['team']=i.team.replace(fx);i=i[i.report_status.isin(['Out','Doubtful'])];IJ={k:set(v) for k,v in i.groupby(['season','week','team']).gsis_id}
qi=pd.concat(inj);qi['team']=qi.team.replace(fx);qi=qi[qi.report_status=='Questionable'];QI={k:set(v) for k,v in qi.groupby(['season','week','team']).gsis_id}
S={k:v for k,v in s.groupby(['game_id','team'])}
sh={};rows=[]
for r in g.itertuples():
    rec={'game_id':r.game_id}
    for side,t in(('a',r.a),('h',r.h)):
        d=sh.setdefault(t,{});out=IJ.get((r.season,r.week,t),set());qs=QI.get((r.season,r.week,t),set())
        for k in groups:rec[f'{side}_{k}']=0.
        for pid,(v,gr) in d.items():
            if pid in out:rec[f'{side}_{gr}']+=v
            elif pid in qs:rec[f'{side}_{gr}']+=.25*v
    rows.append(rec)
    for t in(r.a,r.h):
        x=S.get((r.game_id,t))
        if x is None:continue
        d=sh[t];seen=dict(zip(x.pid,zip(x.pct,x.gr)))
        for pid in list(d):
            if pid not in seen:
                v=d[pid][0]*.80
                if v<.05:del d[pid]
                else:d[pid]=(v,d[pid][1])
        for pid,(v,gr) in seen.items():d[pid]=(.6*d[pid][0]+.4*v if pid in d else .6*v,gr)
J=pd.DataFrame(rows);g=g.merge(J,on='game_id');g.to_pickle('games.pkl')
print(len(g),'games;',T.game_id.nunique(),'with plays; avg snap share lost per team by season');print(g.assign(x=g[[f'a_{k}' for k in groups]].sum(axis=1)).groupby('season').x.mean().round(2).to_dict())
