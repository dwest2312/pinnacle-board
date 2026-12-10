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
    allm = {}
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
        ln = pr[b]["points"] if k["type"] == "spread" else pr[a]["points"]
        allm.setdefault((m["id"], k["type"]), {})[ln] = (pr[a]["price"], pr[b]["price"])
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
        alts = allm.get((m["id"], typ), {})
        mk["alts"] = [[ln, pa, pb] for ln, (pa, pb) in sorted(alts.items())
                      if ln != cur["line"] and abs(ln - cur["line"]) <= 3]

# drop games that started more than 12h ago
cut = now - timedelta(hours=12)
for gid in [g for g, v in games.items() if datetime.fromisoformat(v["start"].replace("Z", "+00:00")) < cut]:
    del games[gid]

state["updated"] = now_iso
state["errors"] = errors
json.dump(state, open(STATE, "w"), indent=1)

# ---------- outputs ----------
def mrow(gid, g):
    s = g["markets"].get("spread"); t = g["markets"].get("total")
    r = {"id": gid, "league": g["league"], "away": g["away"], "home": g["home"],
         "start_ct": ct(g["start"]).strftime("%a %m/%d %I:%M %p"), "live": g.get("live", False)}
    if s:
        c, o = s["cur"], s["open"]
        r.update(home_spread=c["line"], away_spread=-c["line"], away_spread_price=c["a"], home_spread_price=c["b"],
                 open_home_spread=o["line"], open_away_spread_price=o["a"], open_home_spread_price=o["b"],
                 spread_move=round(c["line"] - o["line"], 1), spread_changes=len(s["moves"]),
                 spread_last_line_move_ct=ct(s["last_line_move"]).strftime("%I:%M %p") if s.get("last_line_move") else None,
                 alt_spreads=[{"home": l, "away": -l, "away_price": a, "home_price": b} for l, a, b in s.get("alts", [])])
    if t:
        c, o = t["cur"], t["open"]
        r.update(total=c["line"], over_price=c["a"], under_price=c["b"], open_total=o["line"],
                 open_over_price=o["a"], open_under_price=o["b"], total_move=round(c["line"] - o["line"], 1),
                 total_changes=len(t["moves"]),
                 total_last_line_move_ct=ct(t["last_line_move"]).strftime("%I:%M %p") if t.get("last_line_move") else None,
                 alt_totals=[{"total": l, "over_price": a, "under_price": b} for l, a, b in t.get("alts", [])])
    return r

R = [mrow(gid, g) for gid, g in sorted(games.items(), key=lambda kv: (kv[1]["start"], kv[1]["home"] or ""))]
upd_ct = ct(now_iso).strftime("%a %b %d, %I:%M %p CT")
NAMES = {"NFL": "NFL", "CFB": "College Football", "NBA": "NBA", "CBB": "College Basketball"}
json.dump({"updated_utc": now_iso, "updated_ct": upd_ct, "source": "Pinnacle (full game)",
           "notes": "home_spread is the home team's line; main line = most evenly priced number; 'open' = first number this board recorded; alts within 3 points of main",
           "errors": errors, "games": R}, open("docs/data/latest.json", "w"), indent=1)

def num(x): return f"{x:g}"
def txt_game(r):
    out = []
    head = f"{r['start_ct']}{' LIVE' if r['live'] else ''} | {r['away']} @ {r['home']}"
    out.append(head)
    if "home_spread" in r:
        out.append(f"  SPREAD: {r['away']} {fmt_line(r['away_spread'])} ({fmt_price(r['away_spread_price'])}) / {r['home']} {fmt_line(r['home_spread'])} ({fmt_price(r['home_spread_price'])})"
                   f" | open {r['home']} {fmt_line(r['open_home_spread'])} | move {fmt_line(r['spread_move']) if r['spread_move'] else '0'}"
                   + (f" | last line move {r['spread_last_line_move_ct']}" if r.get('spread_last_line_move_ct') else ""))
        if r["alt_spreads"]:
            out.append("  ALT SPREADS (" + r['home'] + "): " + ", ".join(f"{fmt_line(x['home'])} {fmt_price(x['home_price'])}/{fmt_price(x['away_price'])}" for x in r["alt_spreads"]))
    if "total" in r:
        out.append(f"  TOTAL: {num(r['total'])} O {fmt_price(r['over_price'])} / U {fmt_price(r['under_price'])} | open {num(r['open_total'])} | move {fmt_line(r['total_move']) if r['total_move'] else '0'}"
                   + (f" | last line move {r['total_last_line_move_ct']}" if r.get('total_last_line_move_ct') else ""))
        if r["alt_totals"]:
            out.append("  ALT TOTALS (O/U): " + ", ".join(f"{num(x['total'])} {fmt_price(x['over_price'])}/{fmt_price(x['under_price'])}" for x in r["alt_totals"]))
    return out

def write_txt(fname, lgs):
    L = [f"PINNACLE BOARD - updated {upd_ct}",
         "Main line = most evenly priced number. Open = first number recorded by this board. Move = current minus open.",
         "Alt spreads are from the home team's side: line home price/away price. Alt totals: line over/under.", ""]
    for lg in lgs:
        lr = [r for r in R if r["league"] == lg]
        L.append(f"== {NAMES[lg]} ({len(lr)} games) ==")
        for r in lr: L += txt_game(r)
        L.append("")
    if errors: L.append("ERRORS: " + "; ".join(errors))
    open("docs/" + fname, "w").write("\n".join(L))

ALL = [lg for lg, _ in LEAGUES]
write_txt("board.txt", ALL)
for lg in ALL: write_txt(f"{lg.lower()}.txt", [lg])

e = html.escape
def mv(x):
    if not x: return '<span class="z">0</span>'
    return f'<span class="{"up" if x > 0 else "dn"}">{fmt_line(x)}</span>'

def alt_html(r):
    parts = []
    if r.get("alt_spreads"):
        cells = "".join(f"<tr><td>{fmt_line(x['away'])} {fmt_price(x['away_price'])}</td><td>{fmt_line(x['home'])} {fmt_price(x['home_price'])}</td></tr>" for x in r["alt_spreads"])
        parts.append(f"<table class=alt><tr><th>{e(r['away'])}</th><th>{e(r['home'])}</th></tr>{cells}</table>")
    if r.get("alt_totals"):
        cells = "".join(f"<tr><td>O {num(x['total'])} {fmt_price(x['over_price'])}</td><td>U {num(x['total'])} {fmt_price(x['under_price'])}</td></tr>" for x in r["alt_totals"])
        parts.append(f"<table class=alt><tr><th>Over</th><th>Under</th></tr>{cells}</table>")
    if not parts: return ""
    n = len(r.get("alt_spreads", [])) + len(r.get("alt_totals", []))
    return f"<details><summary>Alt lines ({n})</summary><div class=alts>{''.join(parts)}</div></details>"

def table(lg):
    lr = [r for r in R if r["league"] == lg]
    trs = []
    for r in lr:
        hs = "home_spread" in r; ht = "total" in r
        big = (hs and abs(r["spread_move"]) >= 1) or (ht and abs(r["total_move"]) >= 1.5)
        trs.append(f"""<tr class="{'big' if big else ''}"><td>{e(r['start_ct'])}{' <b class=live>LIVE</b>' if r['live'] else ''}</td>
<td>{e(r['away'])}<br>{e(r['home'])}{alt_html(r)}</td>
<td>{(fmt_line(r['away_spread'])+' '+fmt_price(r['away_spread_price'])+'<br>'+fmt_line(r['home_spread'])+' '+fmt_price(r['home_spread_price'])) if hs else '—'}</td>
<td>{(fmt_line(-r['open_home_spread'])+' '+fmt_price(r['open_away_spread_price'])+'<br>'+fmt_line(r['open_home_spread'])+' '+fmt_price(r['open_home_spread_price'])) if hs else ''}</td>
<td>{mv(r['spread_move']) if hs else ''}<br><small>{e(r.get('spread_last_line_move_ct') or '')}</small></td>
<td>{('O '+num(r['total'])+' '+fmt_price(r['over_price'])+'<br>U '+num(r['total'])+' '+fmt_price(r['under_price'])) if ht else '—'}</td>
<td>{('O '+num(r['open_total'])+' '+fmt_price(r['open_over_price'])+'<br>U '+num(r['open_total'])+' '+fmt_price(r['open_under_price'])) if ht else ''}</td>
<td>{mv(r['total_move']) if ht else ''}<br><small>{e(r.get('total_last_line_move_ct') or '')}</small></td></tr>""")
    if not trs: return f"<h2>{NAMES[lg]}</h2><p>No games posted.</p>"
    return (f'<h2 id="{lg}">{NAMES[lg]} <small>({len(lr)})</small></h2><table class=main><thead><tr><th>Start (CT)</th><th>Matchup</th>'
            f'<th>Spread now</th><th>Spread open</th><th>Move</th><th>Total now</th><th>Total open</th><th>Move</th></tr></thead><tbody>{"".join(trs)}</tbody></table>')

CSS = """body{font:14px/1.35 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#111;background:#fafafa}
header{position:sticky;top:0;background:#fafafa;padding:12px 16px 0;z-index:3;border-bottom:1px solid #ddd}
main{padding:0 16px 24px} h1{font-size:20px;margin:0 0 4px} h2{font-size:16px;margin:18px 0 6px} .meta{color:#555;font-size:13px}
nav.tabs{display:flex;gap:4px;margin-top:10px;flex-wrap:wrap} nav.tabs a{padding:7px 14px;border:1px solid #ccc;border-bottom:none;border-radius:6px 6px 0 0;text-decoration:none;color:#222;background:#eee}
nav.tabs a.on{background:#222;color:#fff;border-color:#222}
table.main{border-collapse:collapse;width:100%;background:#fff} table.main>tbody>tr>td,table.main th{border:1px solid #ddd;padding:4px 6px;vertical-align:top;white-space:nowrap}
table.main th{background:#222;color:#fff;text-align:left} tr.big>td{background:#fff6d6}
.up{color:#0a7d2c;font-weight:600} .dn{color:#b3261e;font-weight:600} .z{color:#999} .live{color:#b3261e}
small{color:#777} a{color:#0645ad} details{margin-top:4px} summary{cursor:pointer;color:#0645ad;font-size:12px}
.alts{display:flex;gap:10px;margin-top:4px} table.alt{border-collapse:collapse;font-size:12px} table.alt td,table.alt th{border:1px solid #e3e3e3;padding:2px 6px;background:#fcfcfc;color:#222;font-weight:normal}
table.alt th{background:#f0f0f0}"""

def page(fname, title, lgs, txt):
    tabs = "".join(f'<a class="{"on" if fname == f else ""}" href="{f}">{n}</a>'
                   for f, n in [("index.html", "All")] + [(f"{lg.lower()}.html", NAMES[lg]) for lg in ALL])
    body = "".join(table(lg) for lg in lgs)
    open("docs/" + fname, "w").write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="300">
<title>{title}</title><style>{CSS}</style></head><body>
<header><h1>Pinnacle Board</h1><div class="meta">Updated {e(upd_ct)} · full-game lines · main = most evenly priced number · Open = first number this board recorded · highlighted: spread moved ≥1 or total ≥1.5 · alt lines within 3 points
· <a href="{txt}">plain text</a> · <a href="data/latest.json">JSON</a>{(' · errors: '+e('; '.join(errors))) if errors else ''}</div>
<nav class="tabs">{tabs}</nav></header><main>{body}</main></body></html>""")

page("index.html", "Pinnacle Board", ALL, "board.txt")
for lg in ALL: page(f"{lg.lower()}.html", f"Pinnacle {NAMES[lg]}", [lg], f"{lg.lower()}.txt")
print(f"{len(R)} games, errors={errors}")
