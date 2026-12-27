"""Keep a permanent record of betting lines and injury reports for Courtline.

Writes to docs/history. Only changes are added, so files stay small.
Lines come from every saved version of docs/data/latest.json, so no move is missed.
"""
import csv, json, os, subprocess, sys, time, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")

OUT = "docs/history"
FEED = "docs/data/latest.json"
ESPN = os.environ.get("ESPN_BASE", "https://site.api.espn.com/apis/site/v2/sports")
SPORTS = {"NBA": ("basketball/nba", 5), "NFL": ("football/nfl", 10)}
GAMES = {**{k: v[0] for k, v in SPORTS.items()}, "CBB": "basketball/mens-college-basketball", "CFB": "football/college-football"}   # leagues whose finished games are graded
# schools Pinnacle spells one way for football and another for basketball
FOOT = {"UL Lafayette": "UL - Lafayette", "UL Monroe": "UL - Monroe", "UTSA": "Texas San Antonio", "Kennesaw State": "Kennesaw St", "Charlotte": "Charlotte U", "Sam Houston": "Sam Houston State", "Southern Mississippi": "Southern Miss"}
LINE_COLS = ["seen_utc", "game_id", "start_ct", "away", "home", "away_spread", "away_price", "home_price", "total", "over_price", "under_price"]
INJURY_COLS = ["seen_utc", "team", "player", "position", "status", "injury", "detail", "return_date", "report_utc"]


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, value):
    with open(path + ".tmp", "w") as f:
        json.dump(value, f, separators=(",", ":"), sort_keys=True)
    os.replace(path + ".tmp", path)


def append(path, cols, rows):
    if not rows:
        return
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(cols)
        w.writerows(rows)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def lines():
    path = f"{OUT}/lines_state.json"
    state = load(path, {"commit": None, "last": {}})
    span = "HEAD"
    if state["commit"]:
        ok = subprocess.run(["git", "merge-base", "--is-ancestor", state["commit"], "HEAD"], capture_output=True).returncode == 0
        span = f"{state['commit']}..HEAD" if ok else "HEAD"
    commits = git("log", "--reverse", "--format=%H", span, "--", FEED).split()
    batch, count = {}, 0
    for sha in commits:
        try:
            feed = json.loads(git("show", f"{sha}:{FEED}"))
        except (ValueError, subprocess.CalledProcessError):
            continue
        seen = feed.get("updated_utc", "")
        for g in feed.get("games", []):
            if g.get("live") or seen <= state["last"].get(f"{g['league']}:{g['id']}", {}).get("t", ""):
                continue
            row = [g.get(k) for k in ("away_spread", "away_spread_price", "home_spread_price", "total", "over_price", "under_price")]
            if all(v is None for v in row):
                continue
            key = f"{g['league']}:{g['id']}"
            if state["last"].get(key, {}).get("v") == row:
                continue
            state["last"][key] = {"v": row, "t": seen}
            batch.setdefault((g["league"], seen[:7]), []).append([seen, g["id"], g.get("start_ct"), g["away"], g["home"], *row])
            count += 1
    for (league, month), rows in batch.items():
        append(f"{OUT}/lines_{league}_{month}.csv", LINE_COLS, rows)
    if commits:
        state["commit"] = commits[-1]
        newest = max((v["t"] for v in state["last"].values()), default="")
        cutoff = datetime.fromtimestamp(time.time() - 30 * 86400, timezone.utc).isoformat()
        state["last"] = {k: v for k, v in state["last"].items() if v["t"] >= cutoff or v["t"] == newest}
        save(path, state)
    return count


def injuries(sport):
    folder, least = SPORTS[sport]
    req = urllib.request.Request(f"{ESPN}/{folder}/injuries", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    teams = data.get("injuries") or []
    if len(teams) < least:
        raise ValueError(f"only {len(teams)} teams listed")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    current = {}
    for t in teams:
        for x in t.get("injuries", []):
            a, d = x.get("athlete") or {}, x.get("details") or {}
            team = (a.get("team") or {}).get("abbreviation") or t.get("displayName", "")
            current[f"{team}|{a.get('displayName', '')}"] = [
                team, a.get("displayName", ""), (a.get("position") or {}).get("abbreviation", ""), x.get("status", ""),
                d.get("type", ""), d.get("detail", ""), d.get("returnDate", ""), x.get("date", "")]
    path = f"{OUT}/injuries_{sport}_now.json"
    before = load(path, {}).get("players", {})
    rows = [[now, *v] for k, v in current.items() if before.get(k) != v]
    rows += [[now, *v[:3], "Off report", "", "", "", ""] for k, v in before.items() if k not in current]
    append(f"{OUT}/injuries_{sport}_{now[:7]}.csv", INJURY_COLS, rows)
    save(path, {"updated_utc": now, "players": current})
    return len(rows)


def track():
    """Score two ideas on new games: NBA totals that moved 3 or more, and NFL unders in wind. Uses the last line seen before the start"""
    path = f"{OUT}/game_track.json"; old = load(path, {"games": {}})["games"]; wind = {}
    for name in sorted(os.listdir(OUT)):
        if name.startswith("weather_NFL_") and name.endswith(".csv"):
            for r in csv.DictReader(open(f"{OUT}/{name}")): wind[r["game_id"].split("_", 2)[2]] = (r["kick_utc"], float(r["wind_mph"] or 0), float(r["gust_mph"] or 0))
    short = {"ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers", "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs", "LV": "Raiders", "LAC": "Chargers", "LA": "Rams", "MIA": "Dolphins", "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants", "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks", "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WAS": "Commanders"}
    blow = {tuple(short.get(t, t) for t in k.split("_")): v for k, v in wind.items()}; now = datetime.now(timezone.utc); G = {}
    for league in GAMES:
        for name in sorted(os.listdir(OUT)):
            if not (name.startswith(f"lines_{league}_") and name.endswith(".csv")): continue
            for r in csv.DictReader(open(f"{OUT}/{name}")):
                if not r["total"]: continue
                seen = datetime.fromisoformat(r["seen_utc"]); t = datetime.strptime(f"{seen.year} {r['start_ct'][4:]}", "%Y %m/%d %I:%M %p")
                if (t - seen.replace(tzinfo=None)).days < -60: t = t.replace(year=t.year + 1)
                t = t.replace(tzinfo=CT).astimezone(timezone.utc)
                if seen > t: continue
                g = G.setdefault(r["game_id"], {"l": league, "a": r["away"], "h": r["home"], "open": float(r["total"])}); g["close"] = float(r["total"]); g["t"] = t.strftime("%Y-%m-%dT%H:%MZ")
                # heavy but still at the opener inside the last six hours: note the side and number the first time it is seen
                try: rows = [("total", float(r["total"]), float(r["over_price"]), float(r["under_price"])), ("spread", float(r["away_spread"]), float(r["away_price"]), float(r["home_price"]))]
                except (ValueError, KeyError): continue
                for m, ln, a, b in rows:
                    first = g.setdefault("o_" + m, ln); g["c_" + m] = ln; ia, ib = (100 / (v + 100) if v > 0 else -v / (100 - v) for v in (a, b)); g["f_" + m] = round(ia / (ia + ib), 4)   # fair chance of the over, or of the away side
                    if ln == first and min(a, b) <= -114 and a != b and t - seen <= timedelta(hours=6): g.setdefault("hv", {}).setdefault(m, [1 if a < b else 2, ln])
    need = {}
    for k, g in G.items():
        if k in old and "m" in old[k]: continue
        t = datetime.fromisoformat(g["t"].replace("Z", "+00:00"))
        if timedelta(hours=4) < now - t < timedelta(days=25): need.setdefault((g["l"], t.astimezone(ET).strftime("%Y%m%d")), []).append(k)
    pin = load("model/cbb/teams.json", {}); first = load("docs/data/projections.json", {}).get("leagues", {}).get("CBB", {}).get("first", {})
    for (league, day), ids in sorted(need.items()):
        with urllib.request.urlopen(urllib.request.Request(f"{ESPN}/{GAMES[league]}/scoreboard?dates={day}" + {"CBB": "&groups=50&limit=500", "CFB": "&groups=80&limit=300"}.get(league, "&limit=100"), headers={"User-Agent": "courtline-history"}), timeout=30) as r: board = json.load(r)
        fin = {}; last = (lambda n: FOOT.get(n, n)) if league in ("CBB", "CFB") else (lambda n: n.split()[-1]); team = (lambda t: pin.get(str(t["id"]), t["displayName"])) if league in ("CBB", "CFB") else (lambda t: last(t["displayName"]))
        for e in board.get("events", []):
            if (e.get("status") or {}).get("type", {}).get("completed"):
                c = e["competitions"][0]["competitors"]; fin[frozenset(team(x["team"]) for x in c)] = {team(x["team"]): int(x["score"]) for x in c}
        for k in ids:
            g = G[k]; s = fin.get(frozenset((last(g["a"]), last(g["h"]))))
            if s is None: continue
            row = {**g, "final": sum(s.values()), "m": s[last(g["a"])] - s[last(g["h"])]}; w = blow.get((last(g["a"]), last(g["h"]))) if league == "NFL" else None
            if w and w[0][:10] == g["t"][:10]: row["wind"], row["gust"] = w[1], w[2]
            if k in first: row["pj"] = first[k]   # our first projection, with Pinnacle's numbers at that moment
            old[k] = row
    save(path, {"checked_utc": now.isoformat(timespec="seconds"), "games": old}); return len(old)


def clean(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower().replace(".", "").replace("'", "").replace("-", " ").split()
    return " ".join(w for w in n if w not in ("jr", "sr", "ii", "iii", "iv"))


def num(x):
    try: return float(str(x).split("/")[0].split("-")[0])
    except ValueError: return 0.0


def stat(row, what):
    """one player's number from an ESPN box score, or None if we do not grade that stat"""
    nba = {"Points": ["PTS"], "Rebounds": ["REB"], "Assists": ["AST"], "Pts & Rebs & Asts": ["PTS", "REB", "AST"], "Threes Made": ["3PT"]}
    nfl = {"Receiving Yards": ["receiving YDS"], "Receptions": ["receiving REC"], "Rushing Yards": ["rushing YDS"], "Rush Attempts": ["rushing CAR"], "Passing Yards": ["passing YDS"], "Pass Completions": ["passing C/ATT"]}
    if what == "Pass Attempts": return float(row["passing C/ATT"].split("/")[1]) if "passing C/ATT" in row else 0.0
    keys = nba.get(what) or nfl.get(what)
    return sum(num(row.get(k, 0)) for k in keys) if keys else None


def alert_results(src="alert", key="alerts"):
    """Win or lose for every alert Dan was sent, at the number Pinnacle had when it went out. Line jumps are graded the same way"""
    path = f"{OUT}/{src}_results.json"; log = load(f"docs/data/{src}_log.json", {}); old = load(path, {key: {}})[key]; now = datetime.now(timezone.utc); boards = {}; sheets = {}; last = lambda n: n.split()[-1]
    def get(u):
        with urllib.request.urlopen(urllib.request.Request(f"{ESPN}/{u}", headers={"User-Agent": "courtline-history"}), timeout=30) as r: return json.load(r)
    for k, x in log.items():
        if "won" in old.get(k, {}): continue
        row = old[k] = dict(x); t = datetime.fromisoformat(x["t"].replace("Z", "+00:00"))
        if not timedelta(hours=2) < now - t < timedelta(days=20): continue
        sp = SPORTS[x["l"]][0]; day = t.astimezone(ET).strftime("%Y%m%d"); b = boards.get((sp, day)) or boards.setdefault((sp, day), get(f"{sp}/scoreboard?dates={day}&limit=100"))
        e = next((e for e in b.get("events", []) if {last(c["team"]["displayName"]) for c in e["competitions"][0]["competitors"]} == {last(x["a"]), last(x["h"])}), None)
        if not e or not (e.get("status") or {}).get("type", {}).get("completed"): continue
        pts = {last(c["team"]["displayName"]): int(c["score"]) for c in e["competitions"][0]["competitors"]}; s = 1 if x["side"] in ("over", "away", "home") else -1
        if x["kind"] == "prop":
            if e["id"] not in sheets:
                P = sheets[e["id"]] = {}
                for team in get(f"{sp}/summary?event={e['id']}").get("boxscore", {}).get("players", []):
                    for c in team.get("statistics", []):
                        for a in c.get("athletes", []):
                            if a.get("didNotPlay") or not a.get("stats"): continue
                            o = P.setdefault(clean(a["athlete"]["displayName"]), {})
                            for l, v in zip(c.get("labels") or c.get("names"), a["stats"]): o[(c["name"] + " " if x["l"] == "NFL" else "") + l] = v
            P = sheets[e["id"]]
            if not P: continue
            me = P.get(clean(x["p"])); got = stat(me, x["what"]) if me else None
            if got is None: row["won"] = None; continue   # did not play, or no stat line: no result
            d = (got - x["line"]) * s
        elif x["what"] == "total": got = sum(pts.values()); d = (got - x["line"]) * s
        else: got = (pts[last(x["a"])] - pts[last(x["h"])]) * (1 if x["side"] == "away" else -1); d = got + x["line"]
        row["got"] = got; row["won"] = 1 if d > 0 else 0 if d < 0 else None
    save(path, {"checked_utc": now.isoformat(timespec="seconds"), key: old}); return sum("won" in v for v in old.values())


def back_to_back():
    """Points + rebounds + assists unders for NBA players whose team played the night before. Pinnacle's last number before tip, bet blind, to see if it holds up"""
    path = f"{OUT}/b2b_results.json"; d = load(path, {}); log = d.get("props", {}); now = datetime.now(timezone.utc); when = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")); last = lambda n: n.split()[-1]; boards = {}
    def get(u):
        with urllib.request.urlopen(urllib.request.Request(f"{ESPN}/basketball/nba/{u}", headers={"User-Agent": "courtline-history"}), timeout=30) as r: return json.load(r)
    def board(day): return boards.get(day) or boards.setdefault(day, get(f"scoreboard?dates={day}&limit=100").get("events", []))
    def teams(e): return {last(c["team"]["displayName"]) for c in e["competitions"][0]["competitors"]}
    games = {(g["away"], g["home"]): g for g in load(FEED, {}).get("games", []) if g["league"] == "NBA" and not g.get("live")}
    P = load("docs/data/nba_props.json", {}); P = P.get("props", P) if isinstance(P, dict) else P
    for p in P:
        if p["stat"] != "Pts & Rebs & Asts" or not now < when(p["start"]) < now + timedelta(hours=20): continue
        t = when(p["start"]); yday = (t.astimezone(ET) - timedelta(days=1)).strftime("%Y%m%d"); played = set().union(*[teams(e) for e in board(yday)] or [set()])
        tired = [x for x in (p["away"], p["home"]) if last(x) in played]
        if not tired: continue
        g = games.get((p["away"], p["home"]), {}); k = f"{p['start'][:10]}|{clean(p['player'])}"
        log[k] = {"p": p["player"], "a": p["away"], "h": p["home"], "t": p["start"], "line": p["line"], "price": p["under_price"], "spread": g.get("away_spread", log.get(k, {}).get("spread")), "tired": tired}
    sheets = {}
    for k, x in log.items():
        t = when(x["t"])
        if "won" in x or not timedelta(hours=2, minutes=30) < now - t < timedelta(days=20): continue
        day = t.astimezone(ET).strftime("%Y%m%d"); e = next((e for e in board(day) if teams(e) == {last(x["a"]), last(x["h"])}), None)
        if not e or not (e.get("status") or {}).get("type", {}).get("completed"): continue
        if e["id"] not in sheets:
            B = sheets[e["id"]] = {}
            for team in get(f"summary?event={e['id']}").get("boxscore", {}).get("players", []):
                for c in team.get("statistics", []):
                    for a in c.get("athletes", []):
                        if not a.get("didNotPlay") and a.get("stats"): B[clean(a["athlete"]["displayName"])] = (last(team["team"]["displayName"]), dict(zip(c.get("labels") or c.get("names"), a["stats"])))
        if not sheets[e["id"]]: continue
        me = sheets[e["id"]].get(clean(x["p"]))
        if not me: x["won"] = None; continue   # did not play
        x["got"] = stat(me[1], "Pts & Rebs & Asts"); x["team"] = me[0]
        x["won"] = "rested" if me[0] not in {last(q) for q in x["tired"]} else 1 if x["got"] < x["line"] else 0 if x["got"] > x["line"] else None
    save(path, {"checked_utc": now.isoformat(timespec="seconds"), "props": log}); return len(log)


def main():
    os.makedirs(OUT, exist_ok=True)
    failed = []
    for name, job in [("lines", lines), *((f"{s} injuries", lambda s=s: injuries(s)) for s in SPORTS), ("finished games", track), ("alert results", alert_results), ("line jumps", lambda: alert_results("jump", "jumps")), ("back-to-backs", back_to_back)]:
        try:
            print(f"{name}: {job()} changes saved")
        except Exception as e:  # one source failing must not stop the others
            failed.append(name)
            print(f"{name}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
    save(f"{OUT}/status.json", {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "failed": failed})


if __name__ == "__main__":
    main()
