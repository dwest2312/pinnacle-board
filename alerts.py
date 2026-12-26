"""Tell Dan when a Pinnacle line starts to move, is heavy but has not moved, a prop gets much stronger, or wind picks up.
Runs inside the board loop. One GitHub issue per message, which GitHub emails to him. Pinnacle lines only, no picks and no model numbers."""
import json, os, subprocess, sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago"); SENT = "docs/data/alerts.json"; LOG = "docs/data/alert_log.json"; JUMP = "docs/data/jump_log.json"
GRADED = {"Points", "Rebounds", "Assists", "Pts & Rebs & Asts", "Threes Made", "Receiving Yards", "Receptions", "Rushing Yards", "Rush Attempts", "Passing Yards", "Pass Completions", "Pass Attempts"}
MOVE = {("NFL", "spread"): 1, ("NFL", "total"): 1, ("NBA", "spread"): 1.5, ("NBA", "total"): 1.5}
DAY_MAX, PROP_MAX = 8, 3
nick = lambda n: "Trail Blazers" if n.endswith("Blazers") else n.split()[-1]
imp = lambda p: 100 / (p + 100) if p > 0 else -p / (-p + 100)
when = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
sg = lambda x: "even" if x == 0 else f"{x:+g}"
clock = lambda t: t.astimezone(CT).strftime("%a %-I:%M %p")
american = lambda d: f"+{round((d - 1) * 100)}" if d >= 2 else f"-{round(100 / (d - 1))}"


def small(stat, ln):
    """skip thin lines: backups, threes, touchdowns, and tiny counts"""
    t = stat.lower()
    if any(w in t for w in ("3", "three", "touchdown", "interception", "field goal", "longest", "steal", "block", "turnover", "double")): return True
    if "yards" in t: return ln < (150 if "passing" in t else 25)
    if "reception" in t: return ln < 2.5
    return ln < (10 if "point" in t or "+" in t or "pts" in t else 3.5)


def before(m, cut):
    """the line as it stood at a past time"""
    seen = [x for x in [m["open"], *m["moves"]] if when(x["ts"]) <= cut]
    return seen[-1] if seen else None


def target(m, first):
    """last number on this side that still beats Pinnacle's fair price by 2% at -110"""
    ok = []
    for ln, a, b in [[m["cur"]["line"], m["cur"]["a"], m["cur"]["b"]], *m.get("alts", [])]:
        p, q = imp(a), imp(b)
        if (p if first else q) / (p + q) * (1 + 100 / 110) >= 1.02: ok.append(ln)
    return ok


def side(g, typ, first, ln):
    """ln is the home line for spreads"""
    if typ == "total": return f"{'Over' if first else 'Under'} {ln:g}"
    return f"{nick(g['away'] if first else g['home'])} {sg(-ln if first else ln)}"


def best(g, typ, first, m):
    ok = target(m, first)
    if not ok: return ""
    if typ == "total": x = max(ok) if first else min(ok); return f"{'Over' if first else 'Under'} {x:g} or {'lower' if first else 'higher'} at -110"
    x = max(ok) if first else min(ok)   # home line: away bettors need it at or below this, home bettors at or above
    return f"{side(g, typ, first, x)} or better at -110"


def rec(kind, g, what, first, c):
    """what was sent, so it can be graded later. line is the bettor's own number: a home line turns around for the away side"""
    spread = what == "spread"; ln = -c["line"] if spread and first else c["line"]
    return {"kind": kind, "l": g["league"], "a": g["away"], "h": g["home"], "t": g["start"], "what": what, "p": g.get("player"), "side": (("away" if first else "home") if spread else ("over" if first else "under")), "line": ln, "price": c["a"] if first else c["b"]}


def follow(log, state, now):
    """keep each alert's latest Pinnacle number until the game starts"""
    for key, x in log.items():
        if when(x["t"]) <= now: continue
        i = key.split("|")[0]; c = None
        if x["kind"] == "prop": c = state["props"].get(i, {}).get("cur")
        else:
            g = next((g for g in state["games"].values() if g["league"] == x["l"] and g["away"] == x["a"] and g["home"] == x["h"] and g["start"][:10] == x["t"][:10]), None); c = g and not g.get("live") and g["markets"].get(x["what"], {}).get("cur")
        if c:
            first = x["side"] in ("over", "away"); x["last"] = [-c["line"] if x["side"] == "away" else c["line"], c["a"] if first else c["b"]]


def jumps(state, log):
    """props whose line moved a full point or more while Pinnacle's price still leans the same way. Kept at the first number that qualified, plus the last one before the game"""
    for pid, p in state["props"].items():
        if p["stat"] not in GRADED: continue
        o = p["open"]; seen = [x for x in [*p["moves"], p["cur"]] if when(x["ts"]) < when(p["start"])]
        for x in seen:
            by = x["line"] - o["line"]
            if abs(by) < 1: continue
            over = by > 0; a, b = imp(x["a"]), imp(x["b"]); f = (a if over else b) / (a + b); k = f"{pid}|jump|{'over' if over else 'under'}"
            if f <= .5 or k in log: continue
            log[k] = {"kind": "prop", "l": p["league"], "a": p["away"], "h": p["home"], "t": p["start"], "what": p["stat"], "p": p["player"], "side": "over" if over else "under", "line": x["line"], "price": x["a"] if over else x["b"], "f": round(f, 4), "open": o["line"], "at": x["ts"]}
        if seen:
            for d in ("over", "under"):
                if f"{pid}|jump|{d}" in log: log[f"{pid}|jump|{d}"]["last"] = [seen[-1]["line"], seen[-1]["a" if d == "over" else "b"]]
    return log


def check(state, weather, sent, now):
    out, day = [], now.astimezone(CT).date(); soon = lambda t: now + timedelta(minutes=10) < t and t.astimezone(CT).date() <= day + timedelta(days=1)
    for gid, g in state["games"].items():
        if g["league"] not in ("NFL", "NBA") or g.get("live") or not soon(when(g["start"])): continue
        if now - when(g.get("seen", g["start"])) > timedelta(hours=1): continue
        name = f"{nick(g['away'])} at {nick(g['home'])}"; t = clock(when(g["start"]))
        for typ, m in g["markets"].items():
            c, o = m["cur"], m["open"]; old = before(m, now - timedelta(hours=6)) or o; by = round(c["line"] - old["line"], 1)
            what = "spread" if typ == "spread" else "total"
            net = c["line"] - o["line"]; push = imp(c["a"]) - imp(c["b"])
            # a move only counts if it is past the opener too and Pinnacle's price is not leaning back the other way
            if abs(by) >= MOVE[g["league"], typ] and net * by > 0 and push * (1 if by > 0 else -1) > -.02:
                first = by > 0; k = f"{gid}|{typ}|move|{first}"   # a higher total helps the over; a higher home line helps the away side
                a = f"{nick(g['away'])} {sg(-old['line'])} to {sg(-c['line'])}" if typ == "spread" else f"{old['line']:g} to {c['line']:g}"
                out.append((0, k, f"{side(g, typ, first, c['line'])}, {name}: line moving", f"**{name}**, {t}\n\nPinnacle's {what} went from {a} in the last 6 hours (opened {sg(-o['line']) if typ == 'spread' else format(o['line'], 'g')}).\n\n**Look for {best(g, typ, first, m)}.** Only a play if your book has not caught up.", rec("move", g, typ, first, c)))
            elif c["line"] == o["line"] and min(c["a"], c["b"]) <= -114:
                first = c["a"] < c["b"]; p, q = imp(c["a"]), imp(c["b"]); f = max(p, q) / (p + q); k = f"{gid}|{typ}|heavy|{first}"; b = best(g, typ, first, m)
                out.append((1, k, f"{side(g, typ, first, c['line'])}, {name}: heavy, hasn't moved", f"**{name}**, {t}\n\nPinnacle is {min(c['a'], c['b'])} on {side(g, typ, first, c['line'])}, and the number is still where it opened. It often moves that way next.\n\n**Look for {side(g, typ, first, c['line'])} at {american(1.02 / f)} or better**" + (f", or {b}." if b else "."), rec("heavy", g, typ, first, c)))
    for k, w in weather.items():
        if w.get("status") == "forecast" and soon(when(w["kick_utc"])) and (w["wind_mph"] >= 15 or w["gust_mph"] >= 25):
            g = next((g for g in state["games"].values() if g["league"] == "NFL" and abs((when(g["start"]) - when(w["kick_utc"])).total_seconds()) < 3600 and TEAM.get(w["home"]) == nick(g["home"])), None)
            if g and "total" in g["markets"]:
                name = f"{nick(g['away'])} at {nick(g['home'])}"; ln = g["markets"]["total"]["cur"]["line"]
                out.append((0, f"{k}|wind", f"Under {ln:g}, {name}: wind", f"**{name}**, {clock(when(g['start']))}\n\nForecast is {w['wind_mph']:.0f} mph with gusts to {w['gust_mph']:.0f}. Unders in 15 mph wind have won 56% of 459 games since 2006.\n\n**Look for Under {ln:g} at -110 or better.**", rec("wind", g, "total", False, g["markets"]["total"]["cur"])))
    P = []
    for pid, p in state["props"].items():
        if not soon(when(p["start"])) or now - when(p["seen"]) > timedelta(hours=1): continue
        c, old = p["cur"], before(p, now - timedelta(hours=3)); ln = c["line"]
        if not old or old["line"] != ln or small(p["stat"], ln): continue
        p1, q1, p0, q0 = imp(c["a"]), imp(c["b"]), imp(old["a"]), imp(old["b"]); f1, f0 = p1 / (p1 + q1), p0 / (p0 + q0); first = f1 > f0; now_f, was_f = (f1, f0) if first else (1 - f1, 1 - f0); pr, was = (c["a"], old["a"]) if first else (c["b"], old["b"])
        if now_f >= .54 and now_f - was_f >= .03 and pr >= -165:
            s = "Over" if first else "Under"; P.append((now_f - was_f, f"{pid}|prop|{first}", f"{p['player']} {s.lower()} {ln:g} {p['stat'].lower()}: getting stronger", f"**{p['player']}, {s} {ln:g} {p['stat'].lower()}**\n\n{nick(p['away'])} at {nick(p['home'])}, {clock(when(p['start']))}\n\nPinnacle went from {was:+d} to {pr:+d} in the last 3 hours, with the line still {ln:g}.\n\n**Check it in Courtline first,** then look for a book that is behind.", rec("prop", p, p["stat"], first, c)))
    out += [(2, *x[1:]) for x in sorted(P, reverse=True)]
    today = str(day); n = sum(v == today for v in sent.values()); np_ = sum(v == today and "|prop|" in k for k, v in sent.items()); pick = []
    for x in sorted(out, key=lambda x: x[0]):
        if x[1] in sent or n >= DAY_MAX or (x[0] == 2 and np_ >= PROP_MAX): continue
        pick.append(x); n += 1; np_ += x[0] == 2
    return pick, out


TEAM = {"ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers", "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs", "LV": "Raiders", "LAC": "Chargers", "LA": "Rams", "MIA": "Dolphins", "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants", "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks", "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WAS": "Commanders"}


def main():
    now = datetime.now(timezone.utc)
    state = json.load(open("docs/data/state.json")); log = json.load(open(LOG)) if os.path.exists(LOG) else {}
    follow(log, state, now); json.dump(log, open(LOG, "w"), indent=0)
    J = jumps(state, json.load(open(JUMP)) if os.path.exists(JUMP) else {}); old = now - timedelta(days=10)
    json.dump({k: v for k, v in J.items() if when(v["t"]) > old}, open(JUMP, "w"), indent=0)   # results are kept for good in docs/history/jump_results.json
    if not 9 <= now.astimezone(CT).hour < 22: return 0
    sent = json.load(open(SENT)) if os.path.exists(SENT) else {}
    try: weather = json.load(open("docs/history/weather_NFL_now.json"))["games"]
    except Exception: weather = {}
    pick, _ = check(state, weather, sent, now); repo = os.environ["REPO"]; today = str(now.astimezone(CT).date())
    for _, key, title, body, row in pick:
        r = subprocess.run(["gh", "issue", "create", "-R", repo, "--title", title, "--body", body, "--assignee", repo.split("/")[0]], capture_output=True, text=True)
        if r.returncode: print("alert failed", r.stderr[:200]); break
        sent[key] = today; log[key] = {**row, "sent": now.isoformat(timespec="seconds"), "title": title.split(":")[0]}; print("sent:", title)
    json.dump(log, open(LOG, "w"), indent=0)
    keep = str(now.astimezone(CT).date() - timedelta(days=5)); json.dump({k: v for k, v in sent.items() if v >= keep}, open(SENT, "w"), indent=0)
    return 0


if __name__ == "__main__": sys.exit(main())
