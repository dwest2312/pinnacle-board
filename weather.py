"""Kickoff wind and temperature forecasts for upcoming outdoor NFL games (Open-Meteo, free, no key)."""
import csv, json, os, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/history"
CT = ZoneInfo("America/Chicago")
# Outdoor stadiums only. Domes and retractable roofs are treated as indoors.
SITES = {"BAL": (39.278, -76.623), "BUF": (42.774, -78.787), "CAR": (35.226, -80.853), "CHI": (41.862, -87.617),
         "CIN": (39.095, -84.516), "CLE": (41.506, -81.700), "DEN": (39.744, -105.020), "GB": (44.501, -88.062),
         "JAX": (30.324, -81.638), "KC": (39.049, -94.484), "MIA": (25.958, -80.239), "NE": (42.091, -71.264),
         "NYG": (40.814, -74.074), "NYJ": (40.814, -74.074), "PHI": (39.901, -75.168), "PIT": (40.447, -80.016),
         "SEA": (47.595, -122.332), "SF": (37.403, -121.970), "TB": (27.976, -82.503), "TEN": (36.166, -86.771),
         "WAS": (38.908, -76.864)}
GAMES = os.environ.get("GAMES_URL", "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv")
METEO = os.environ.get("METEO_URL", "https://api.open-meteo.com/v1/forecast")


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "courtline-history"}), timeout=30) as r:
                return r.read().decode()
        except Exception:
            if i == 2:
                raise
            time.sleep(4)


def main():
    now = datetime.now(timezone.utc)
    games, failed = {}, []
    for g in csv.DictReader(get(GAMES).splitlines()):
        if not g["gameday"] or g["gameday"] < (now - timedelta(days=1)).strftime("%Y-%m-%d") or not g["gametime"]:
            continue
        kick = datetime.strptime(g["gameday"] + g["gametime"], "%Y-%m-%d%H:%M").replace(tzinfo=ZoneInfo("America/New_York"))
        if not now < kick < now + timedelta(days=10):
            continue
        row = {"kick_utc": kick.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "away": g["away_team"], "home": g["home_team"]}
        site = SITES.get(g["home_team"])
        if g.get("location") == "Neutral":
            row["status"] = "neutral site, no forecast"
        elif not site:
            row["status"] = "indoors"
        else:
            try:
                h = json.loads(get(f"{METEO}?latitude={site[0]}&longitude={site[1]}&hourly=temperature_2m,wind_speed_10m,wind_gusts_10m,precipitation"
                                   "&temperature_unit=fahrenheit&wind_speed_unit=mph&timeformat=unixtime&timezone=GMT&forecast_days=12"))["hourly"]
                k = [i for i, t in enumerate(h["time"]) if kick.timestamp() - 1800 <= t <= kick.timestamp() + 3 * 3600]
                if len(k) < 3 or any(h[c][i] is None for c in ("temperature_2m", "wind_speed_10m") for i in k):
                    raise ValueError("forecast does not cover the game")
                m = lambda c: round(sum(h[c][i] or 0 for i in k) / len(k), 1)
                row.update(status="forecast", temp_f=m("temperature_2m"), wind_mph=m("wind_speed_10m"), gust_mph=m("wind_gusts_10m"),
                           rain_in=round(sum(h["precipitation"][i] or 0 for i in k) / 25.4, 2))
                time.sleep(0.3)
            except Exception as e:
                row["status"] = "missing"
                failed.append(f"{g['game_id']}: {e}"[:150])
        games[g["game_id"]] = row
    os.makedirs(OUT, exist_ok=True)
    stamp = now.strftime("%Y-%m-%dT%H:%MZ")
    outdoor = sum(r["status"] in ("forecast", "missing") for r in games.values())
    if failed and len(failed) == outdoor:  # service down: keep the last good file, whose timestamp shows its age
        print("all forecasts failed", failed[:2])
        return 1
    tmp = f"{OUT}/weather_NFL_now.json.tmp"
    json.dump({"checked_utc": stamp, "failed": failed, "games": games}, open(tmp, "w"), indent=0, sort_keys=True)
    os.replace(tmp, f"{OUT}/weather_NFL_now.json")
    path = f"{OUT}/weather_NFL_{now:%Y-%m}.csv"
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["seen_utc", "game_id", "kick_utc", "temp_f", "wind_mph", "gust_mph", "rain_in"])
        for k, r in games.items():
            if r["status"] == "forecast":
                w.writerow([stamp, k, r["kick_utc"], r["temp_f"], r["wind_mph"], r["gust_mph"], r["rain_in"]])
    print(len(games), "games,", len(failed), "failed", failed[:3])
    return 0


if __name__ == "__main__":
    sys.exit(main())
