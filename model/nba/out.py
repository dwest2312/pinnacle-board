import os,json;os.environ['UPCOMING']='up.pkl'
from fit import *
z=np.load('z.npy');pm,pt,*_=build(z,True);u=g.index[g.game_id<0];l=pd.read_pickle('upl.pkl');J=json.load(open('injuries_NBA_now.json'));R=[]
fx={'WSH':'WAS','UTAH':'UTA','GS':'GSW','NY':'NYK','SA':'SAS','NO':'NOP'}
last={t:g.date[(g.game_id>0)&((g.a==t)|(g.h==t))].max() for t in set(l.a)|set(l.h)}
base=d[(d.season==y.max())&(d.minutes>0)].groupby('athlete_display_name').minutes.mean()
for i,r in zip(u,l.itertuples()):
    note=[]
    for t in(r.a,r.h):
        o=[(v[1],v[3]) for v in J['players'].values() if fx.get(v[0],v[0])==t];o=sorted([(base.get(n,0),n,s) for n,s in o if base.get(n,0)>=15],reverse=True)[:5]
        note.append([t,[n+(' (questionable)' if s.lower() not in('out','suspension') else '') for _,n,s in o]])
    R.append(dict(league='NBA',a=r.a,h=r.h,start=r.t.tz_localize('America/Chicago').tz_convert('UTC').strftime('%Y-%m-%dT%H:%MZ'),margin=round(float(pm[i]),1),total=round(float(pt[i]),1),missing=note,flags=[]))
json.dump(dict(rows=R,through=str(g.date[g.game_id>0].max().date()),injuries=J.get('checked_utc','')),open('out.json','w'));print(len(R),'NBA projections')
