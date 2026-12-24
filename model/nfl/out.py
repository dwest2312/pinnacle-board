import json
from fit5 import *;import model
z=np.load('z5.npy');pm,pt,*_=build(z,True);R=[];now=pd.Timestamp.now(tz='UTC');fx={'LA':'LAR'}
for i in g.index[g.home_score.isna()]:
    k=pd.Timestamp(f'{g.gameday[i]} {g.gametime[i]}',tz='America/New_York').tz_convert('UTC')
    if not now<k<now+pd.Timedelta(days=8):continue
    f=[]
    if g.game_id[i] in model.QBFLAG:f.append(model.QBFLAG[g.game_id[i]])
    if g.game_id[i] in model.NOWX:f.append('No weather forecast yet, so the total is less reliable')
    q=[g.away_qb_name[i],g.home_qb_name[i]]
    if not all(isinstance(v,str) for v in q):f.append('Starting quarterback not confirmed')
    wx=None if not out[i] or g.game_id[i] in model.NOWX else [round(float(g.temp[i])),round(float(g.wind[i]))]
    R.append(dict(league='NFL',a=fx.get(g.a[i],g.a[i]),h=fx.get(g.h[i],g.h[i]),start=k.strftime('%Y-%m-%dT%H:%MZ'),margin=round(float(pm[i]),1),total=round(float(pt[i]),1),qb=[v if isinstance(v,str) else None for v in q],weather=wx,flags=f))
json.dump(dict(rows=R,through=str(g.date[g.home_score.notna()].max().date())),open('out.json','w'));print(len(R),'NFL projections')
