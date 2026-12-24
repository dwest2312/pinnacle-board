import pandas as pd,numpy as np,warnings;warnings.filterwarnings('ignore')
fx={'WSH':'WAS','UTAH':'UTA','GS':'GSW','NY':'NYK','SA':'SAS','NO':'NOP','PHO':'PHX','NJ':'BKN','CHA':'CHA'}
D=[];T=[]
for y in range(2010,1+max(int(f[3:7]) for f in __import__('glob').glob('pb_*.csv'))):
    d=pd.read_csv(f'pb_{y}.csv',low_memory=False);d=d[d.season_type.isin([2,3,5])]
    d['team']=d.team_abbreviation.replace(fx);d['season']=y;D.append(d)
    t=pd.read_csv(f'tb_{y}.csv',low_memory=False);t=t[t.season_type.isin([2,3,5])];t['season']=y;T.append(t)
D=pd.concat(D);T=pd.concat(T);T['team']=T.team_abbreviation.replace(fx)
print('teams per season',D.groupby('season').team.nunique().to_dict())
num='minutes points field_goals_attempted free_throws_attempted three_point_field_goals_made three_point_field_goals_attempted offensive_rebounds defensive_rebounds assists steals blocks turnovers fouls plus_minus'.split()
for c in num:D[c]=pd.to_numeric(D[c].astype(str).str.replace('+',''),errors='coerce')
good=set(T.team[T.season==2025].unique());good={t for t in good if (T[(T.season==2025)&(T.team==t)].shape[0]>60)};print(len(good),'NBA teams')
D=D[D.team.isin(good)];T=T[T.team.isin(good)]
c=T.groupby('game_id').size();ok=set(c[c==2].index);T=T[T.game_id.isin(ok)]
hs=T[T.team_home_away=='home'].set_index('game_id');as_=T[T.team_home_away=='away'].set_index('game_id')
g=pd.DataFrame({'date':pd.to_datetime(hs.game_date),'season':hs.season,'st':hs.season_type,'h':hs.team,'a':as_.team,'sh':pd.to_numeric(hs.team_score),'sa':pd.to_numeric(as_.team_score)}).dropna()
for s,q in(('h',hs),('a',as_)):
    for k,n in(('p3m','three_point_field_goals_made'),('p3a','three_point_field_goals_attempted'),('ftm','free_throws_made'),('fta','free_throws_attempted'),('fga','field_goals_attempted'),('orb','offensive_rebounds'),('tov','total_turnovers')):g[f'{s}_{k}']=pd.to_numeric(q[n],errors='coerce')
g=g.reset_index().sort_values(['date','game_id']).reset_index(drop=True)
n=pd.read_csv('neutral.csv',parse_dates=['date']);g=g.merge(n,on=['date','a','h'],how='left');g['neutral']=g.neutral.fillna(0)
g['lnM']=np.nan;g['lnT']=np.nan;print(len(g),'games through',g.date.max().date())
D=D[D.game_id.isin(set(g.game_id))].drop_duplicates(['game_id','athlete_id'])
inj=D.reason.fillna('').str.upper();D['cd']=inj.str.contains("COACH")
D['minutes']=D.minutes.fillna(0);D['out']=(D.minutes==0)&~(D.cd|inj.eq(''))
print('minutes per team-game',D.groupby(['game_id','team']).minutes.sum().groupby(D.groupby(['game_id','team']).season.first()).median().to_dict())
print('played but no plus-minus',round(D[(D.minutes>0)].plus_minus.isna().mean(),4),'| listed out',int(D.out.sum()))
g.to_pickle('g.pkl');D[['game_id','season','team','athlete_id','athlete_display_name','starter','out','cd']+num].to_pickle('d.pkl')
