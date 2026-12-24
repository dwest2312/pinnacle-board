"""Keep a permanent record of betting lines and injury reports for Courtline.

Writes to docs/history. Only changes are added, so files stay small.
Lines come from every saved version of docs/data/latest.json, so no move is missed.
"""
import csv, json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timezone

OUT = "docs/history"
FEED = "docs/data/latest.json"
ESPN = os.environ.get("ESPN_BASE", "https://site.api.espn.com/apis/site/v2/sports")
SPORTS = {"NBA": ("basketball/nba", 5), "NFL": ("football/nfl", 10)}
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


def main():
    os.makedirs(OUT, exist_ok=True)
    failed = []
    for name, job in [("lines", lines), *((f"{s} injuries", lambda s=s: injuries(s)) for s in SPORTS)]:
        try:
            print(f"{name}: {job()} changes saved")
        except Exception as e:  # one source failing must not stop the others
            failed.append(name)
            print(f"{name}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
    save(f"{OUT}/status.json", {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "failed": failed})


if __name__ == "__main__":
    main()
