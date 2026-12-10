"""Pull Pinnacle main spreads/totals for NFL, NCAAF, NBA, NCAAB and build a static board."""
import json, os, urllib.request, html
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

API = "https://guest.api.arcadia.pinnacle.com/0.1"
HDR = {"X-API-Key": "CmX2KcMrXuFmNg6YFbmTxE0y9CIrOi0R", "Referer": "https://www.pinnacle.com/",
       "Accept": "application/json", "User-Agent": "Mozilla/5.0"}
LEAGUES = [("NFL", 889), ("CFB", 880), ("NBA", 487), ("CBB", 493)]
CT = ZoneInfo("America/Chicago")
STATE = "docs/data/state.json"

def get(path):
    req = urllib.request.Request(API + path, headers=HDR)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def ct(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(CT)

def fmt_price(p):
    return f"{p:+d}" if p is not None else ""

def fmt_line(x):
    if x is None: return ""
    s = f"{x:+g}" if x != 0 else "PK"
    return s

now = datetime.now(timezone.utc)
now_iso = now.isoformat(timespec="seconds")
state = json.load(open(STATE)) if os.path.exists(STATE) else {"games": {}}
games = state["games"]
errors = []

for lg, lid in LEAGUES:
    try:
        mus = get(f"/leagues/{lid}/matchups")
        mks = get(f"/leagues/{lid}/markets/straight")
    except Exception as e:
        errors.append(f"{lg}: {e}")
        continue
    mus = {m["id"]: m for m in mus if m.get("type") == "matchup" and not m.get("parentId")
           and len(m.get("participants", [])) == 2}
    def imp(p):
        return 100 / (p + 100) if p > 0 else -p / (-p + 100)
    best = {}
    for k in mks:
        m = mus.get(k["matchupId"])
        if not m or k.get("period") != 0 or k["type"] not in ("spread", "total") or k.get("status") != "open":
            continue
        pr = {p["designation"]: p for p in k["prices"]}
        a, b = ("away", "home") if k["type"] == "spread" else ("over", "under")
        if a not in pr or b not in pr or pr[b].get("points") is None:
            continue
        # main line = the number whose two prices are closest to even (what pinnacle.com displays)
        score = abs(imp(pr[a]["price"]) - imp(pr[b]["price"]))
        key = (m["id"], k["type"])
        if key not in best or score < best[key][0]:
            best[key] = (score, m, k["type"], {"line": pr[b]["points"] if k["type"] == "spread" else pr[a]["points"],
                                                "a": pr[a]["price"], "b": pr[b]["price"]})
    for (_, typ), (_, m, typ, cur) in best.items():
        gid = str(m["id"])
        names = {p["alignment"]: p["name"] for p in m["participants"]}
        g = games.setdefault(gid, {"league": lg, "away": names.get("away"), "home": names.get("home"),
                                   "start": m["startTime"], "markets": {}})
        g["start"] = m["startTime"]; g["live"] = bool(m.get("isLive")); g["seen"] = now_iso
        mk = g["markets"].setdefault(typ, {"open": dict(cur, ts=now_iso), "moves": []})
        last = mk.get("cur")
        if last and (last["line"], last["a"], last["b"]) != (cur["line"], cur["a"], cur["b"]):
            mk["moves"].append(dict(cur, ts=now_iso, prev_line=last["line"]))
            mk["moves"] = mk["moves"][-40:]
            if last["line"] != cur["line"]:
                mk["last_line_move"] = now_iso
        mk["cur"] = dict(cur, ts=now_iso)

# drop games that started more than 12h ago
cut = now - timedelta(hours=12)
for gid in [g for g, v in games.items() if datetime.fromisoformat(v["start"].replace("Z", "+00:00")) < cut]:
    del games[gid]

state["updated"] = now_iso
state["errors"] = errors
json.dump(state, open(STATE, "w"), indent=1)

# ---------- outputs ----------
def rows():
    out = []
    for gid, g in sorted(games.items(), key=lambda kv: (kv[1]["start"], kv[1]["home"] or "")):
        s = g["markets"].get("spread"); t = g["markets"].get("total")
        r = {"id": gid, "league": g["league"], "away": g["away"], "home": g["home"],
             "start_ct": ct(g["start"]).strftime("%a %m/%d %I:%M %p"), "live": g.get("live", False)}
        if s:
            c, o = s["cur"], s["open"]
            r.update(home_spread=c["line"], away_spread=-c["line"], away_spread_price=c["a"], home_spread_price=c["b"],
                     open_home_spread=o["line"], open_away_spread_price=o["a"], open_home_spread_price=o["b"],
                     spread_move=round(c["line"] - o["line"], 1), spread_changes=len(s["moves"]),
                     spread_last_line_move_ct=ct(s["last_line_move"]).strftime("%I:%M %p") if s.get("last_line_move") else None)
        if t:
            c, o = t["cur"], t["open"]
            r.update(total=c["line"], over_price=c["a"], under_price=c["b"], open_total=o["line"],
                     open_over_price=o["a"], open_under_price=o["b"], total_move=round(c["line"] - o["line"], 1),
                     total_changes=len(t["moves"]),
                     total_last_line_move_ct=ct(t["last_line_move"]).strftime("%I:%M %p") if t.get("last_line_move") else None)
        out.append(r)
    return out

R = rows()
upd_ct = ct(now_iso).strftime("%a %b %d, %I:%M %p CT")
json.dump({"updated_utc": now_iso, "updated_ct": upd_ct, "source": "Pinnacle (main lines, full game)",
           "notes": "home_spread is the home team's line; 'open' = first number this board recorded",
           "errors": errors, "games": R}, open("docs/data/latest.json", "w"), indent=1)

# plain text board (easy for AI tools to read)
lines = [f"PINNACLE BOARD - updated {upd_ct}", "Open = first number recorded by this board. Move = current minus open.", ""]
for lg, _ in LEAGUES:
    lr = [r for r in R if r["league"] == lg]
    if not lr: continue
    lines.append(f"== {lg} ({len(lr)} games) ==")
    for r in lr:
        sp = (f"{r['away']} {fmt_line(r['away_spread'])} ({fmt_price(r['away_spread_price'])}) / {r['home']} {fmt_line(r['home_spread'])} ({fmt_price(r['home_spread_price'])})"
              f" | open {r['home']} {fmt_line(r['open_home_spread'])} | move {fmt_line(r['spread_move']) if r['spread_move'] else '0'}") if "home_spread" in r else f"{r['away']} @ {r['home']} | spread n/a"
        tt = (f"Total {r['total']:g} O {fmt_price(r['over_price'])} / U {fmt_price(r['under_price'])} | open {r['open_total']:g} | move {fmt_line(r['total_move']) if r['total_move'] else '0'}") if "total" in r else "total n/a"
        lines.append(f"{r['start_ct']}{' LIVE' if r['live'] else ''} | {sp} | {tt}")
    lines.append("")
open("docs/board.txt", "w").write("\n".join(lines))

# html
def mv(x):
    if not x: return '<span class="z">0</span>'
    return f'<span class="{"up" if x > 0 else "dn"}">{fmt_line(x)}</span>'
e = html.escape
parts = []
for lg, _ in LEAGUES:
    lr = [r for r in R if r["league"] == lg]
    if not lr: continue
    trs = []
    for r in lr:
        hs = "home_spread" in r; ht = "total" in r
        big = (hs and abs(r["spread_move"]) >= 1) or (ht and abs(r["total_move"]) >= 1.5)
        trs.append(f"""<tr class="{'big' if big else ''}"><td>{e(r['start_ct'])}{' <b class=live>LIVE</b>' if r['live'] else ''}</td>
<td>{e(r['away'])}<br>{e(r['home'])}</td>
<td>{(fmt_line(r['away_spread'])+' '+fmt_price(r['away_spread_price'])+'<br>'+fmt_line(r['home_spread'])+' '+fmt_price(r['home_spread_price'])) if hs else '—'}</td>
<td>{(fmt_line(-r['open_home_spread'])+' '+fmt_price(r['open_away_spread_price'])+'<br>'+fmt_line(r['open_home_spread'])+' '+fmt_price(r['open_home_spread_price'])) if hs else ''}</td>
<td>{mv(r['spread_move']) if hs else ''}<br><small>{e(r.get('spread_last_line_move_ct') or '')}</small></td>
<td>{('O '+format(r['total'],'g')+' '+fmt_price(r['over_price'])+'<br>U '+format(r['total'],'g')+' '+fmt_price(r['under_price'])) if ht else '—'}</td>
<td>{('O '+format(r['open_total'],'g')+' '+fmt_price(r['open_over_price'])+'<br>U '+format(r['open_total'],'g')+' '+fmt_price(r['open_under_price'])) if ht else ''}</td>
<td>{mv(r['total_move']) if ht else ''}<br><small>{e(r.get('total_last_line_move_ct') or '')}</small></td></tr>""")
    parts.append(f'<h2 id="{lg}">{lg} <small>({len(lr)})</small></h2><table><thead><tr><th>Start (CT)</th><th>Matchup</th><th>Spread now</th><th>Spread open</th><th>Move</th><th>Total now</th><th>Total open</th><th>Move</th></tr></thead><tbody>{"".join(trs)}</tbody></table>')
nav = " · ".join(f'<a href="#{lg}">{lg}</a>' for lg, _ in LEAGUES)
open("docs/index.html", "w").write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="300">
<title>Pinnacle Board</title><style>
body{{font:14px/1.35 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:16px;color:#111;background:#fafafa}}
h1{{font-size:20px;margin:0 0 4px}} h2{{font-size:16px;margin:22px 0 6px}} .meta{{color:#555}}
table{{border-collapse:collapse;width:100%;background:#fff}} th,td{{border:1px solid #ddd;padding:4px 6px;vertical-align:top;white-space:nowrap}}
th{{background:#222;color:#fff;position:sticky;top:0;text-align:left}} tr.big td{{background:#fff6d6}}
.up{{color:#0a7d2c;font-weight:600}} .dn{{color:#b3261e;font-weight:600}} .z{{color:#999}} .live{{color:#b3261e}}
small{{color:#777}} a{{color:#0645ad}}</style></head><body>
<h1>Pinnacle Board</h1><div class="meta">Updated {e(upd_ct)} · main full-game lines · Open = first number this board recorded · highlighted rows: spread moved ≥1 or total moved ≥1.5<br>{nav} · <a href="board.txt">plain text</a> · <a href="data/latest.json">JSON</a>{(' · errors: '+e('; '.join(errors))) if errors else ''}</div>
{''.join(parts) or '<p>No games posted.</p>'}
</body></html>""")
print(f"{len(R)} games, errors={errors}")
