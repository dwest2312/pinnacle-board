"""Upcoming NBA games from the history feed + current injury list. Pregame information only."""
import pandas as pd,numpy as np,json,unicodedata,re,sys
g=pd.read_pickle('g.pkl');d=pd.read_pickle('d.pkl');d=d[d.athlete_id.notna()].merge(g[['game_id','date']],on='game_id')
now=pd.Timestamp(sys.argv[1]) if len(sys.argv)>1 else pd.Timestamp.now(tz='America/Chicago').tz_localize(None)
N=dict(zip("Atlanta Hawks,Boston Celtics,Brooklyn Nets,Charlotte Hornets,Chicago Bulls,Cleveland Cavaliers,Dallas Mavericks,Denver Nuggets,Detroit Pistons,Golden State Warriors,Houston Rockets,Indiana Pacers,Los Angeles Clippers,Los Angeles Lakers,Memphis Grizzlies,Miami Heat,Milwaukee Bucks,Minnesota Timberwolves,New Orleans Pelicans,New York Knicks,Oklahoma City Thunder,Orlando Magic,Philadelphia 76ers,Phoenix Suns,Portland Trail Blazers,Sacramento Kings,San Antonio Spurs,Toronto Raptors,Utah Jazz,Washington Wizards".split(','),"ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split()))
import glob
l=pd.concat([pd.read_csv(f) for f in sorted(glob.glob('lines/lines_NBA_*.csv'))[-2:]]);l=l.groupby('game_id').last().reset_index()
_s=pd.to_datetime(l.seen_utc,utc=True,format='ISO8601').dt.tz_convert('America/Chicago').dt.tz_localize(None);l['t']=pd.to_datetime(_s.dt.year.astype(str)+' '+l.start_ct.str[4:],format='%Y %m/%d %I:%M %p');l.loc[l.t<_s-pd.Timedelta(days=60),'t']+=pd.DateOffset(years=1);l=l[(l.t>now)&(l.t<now+pd.Timedelta(days=4))].sort_values('t');l['a']=l.away.map(N);l['h']=l.home.map(N)
print('last finished game in data',g.date.max().date(),'| upcoming with lines',len(l),'unmapped',int(l.a.isna().sum()+l.h.isna().sum()))
fx={'WSH':'WAS','UTAH':'UTA','GS':'GSW','NY':'NYK','SA':'SAS','NO':'NOP'}
nm=lambda s:re.sub(r'[^a-z]','',re.sub(r'\b(jr|sr|ii|iii|iv)\b','',unicodedata.normalize('NFD',str(s)).encode('ascii','ignore').decode().lower().replace('.','')))
J={(fx.get(v[0],v[0]),nm(v[1])):v for v in json.load(open('injuries_NBA_now.json'))['players'].values()}
c=d[d.season==d.season.max()].sort_values('date');la=c.groupby('athlete_id').tail(1).set_index('athlete_id');av10=c[c.minutes>0].groupby('athlete_id').minutes.apply(lambda v:v.tail(10).mean())
seen=set();G=[];D=[]
W={'out':0.,'doubtful':.02,'suspension':0.,'questionable':.54,'day-to-day':.54,'probable':.92,'available':.86}  # real play rates from official reports, 2021-22 on
for i,r in enumerate(l.itertuples()):
    k=-(i+1);G.append(dict(game_id=k,date=r.t.normalize(),season=int(g.season.max()),st=2,h=r.h,a=r.a,neutral=0,lnM=r.away_spread,lnT=r.total))
    for t in(r.h,r.a):
        for pid,q in la[la.team==t].iterrows():
            j=J.get((t,nm(q.athlete_display_name)));age=(r.t-q.date).days
            if j is None and age>21 and av10.get(pid,0)<15:continue
            pb=1. if j is None else W.get(j[3].lower(),.5)
            if j is not None:seen.add((t,nm(q.athlete_display_name)))
            D.append(dict(game_id=k,season=int(g.season.max()),team=t,athlete_id=pid,athlete_display_name=q.athlete_display_name,out=True,prob=pb,minutes=0.,cd=False))
tm=set(l.a)|set(l.h);miss=[v[1] for k,v in J.items() if k[0] in tm and k not in seen]
print('injury statuses',pd.Series([v[3] for v in J.values()]).value_counts().to_dict());print('listed but have not played this season / not matched:',len(miss),miss[:40])
pd.to_pickle((pd.DataFrame(G),pd.DataFrame(D)),'up.pkl');l[['t','a','h','away_spread','total','away','home']].to_pickle('upl.pkl')
