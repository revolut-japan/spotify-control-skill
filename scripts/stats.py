"""聆听数据：最近播放、最常听排行、本地播放记录与统计（仅用 Python 标准库）。

数据库：~/.config/spotify-control/history.db（SQLite）
时区：  ~/.config/spotify-control/config.json 里的 "timezone"，或环境变量 SPOTIFY_STATS_TZ，默认 Asia/Hong_Kong

说明：Spotify 的「最近播放」接口只返回最近 50 首、且只记录听了 30 秒以上的歌。
`log` 需要定期运行（例如每 20 分钟）才能攒出完整记录；收听分钟数是估算值。
"""
import datetime as dt
import glob
import json
import os
import sqlite3
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

import spotify as sp

DB_FILE = os.path.join(sp.CONF_DIR, "history.db")
MIN_PLAY_MS = 30_000  # Spotify 统计「播放」的门槛


def tz():
    name = os.environ.get("SPOTIFY_STATS_TZ")
    if not name and os.path.exists(sp.CONFIG_FILE):
        with open(sp.CONFIG_FILE) as f:
            name = json.load(f).get("timezone")
    return ZoneInfo(name or "Asia/Hong_Kong")


def db():
    os.makedirs(sp.CONF_DIR, exist_ok=True)
    con = sqlite3.connect(DB_FILE)
    con.execute("""CREATE TABLE IF NOT EXISTS plays (
        played_at   TEXT PRIMARY KEY,  -- UTC ISO 时间，Spotify 记录的播放（结束）时刻
        track_id    TEXT,
        track_name  TEXT,
        artists     TEXT,
        album       TEXT,
        release_year INTEGER,
        duration_ms INTEGER,
        ms_played   INTEGER,           -- 导入的官方数据才有；接口记录为 NULL，按估算
        source      TEXT               -- api / import
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS plays_track ON plays(track_name, played_at)")
    return con


def parse_utc(s):
    s = s.replace("Z", "+00:00")
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def year_of(date_str):
    try:
        return int((date_str or "")[:4])
    except ValueError:
        return None


# ---------- 实时接口 ----------

def recent(limit=20):
    res = sp.api("GET", "/me/player/recently-played", {"limit": min(int(limit), 50)})
    items = res.get("items", [])
    if not items:
        print("没有最近播放记录。")
        return
    z = tz()
    for it in items:
        t = it["track"]
        when = parse_utc(it["played_at"]).astimezone(z).strftime("%m-%d %H:%M")
        print(f"{when}  {t['name']} — {', '.join(a['name'] for a in t['artists'])}")


def top(kind="tracks", time_range="short", limit=20):
    rng = {"short": "short_term", "medium": "medium_term", "long": "long_term"}.get(time_range, time_range)
    label = {"short_term": "最近 4 周", "medium_term": "最近 6 个月", "long_term": "最近 1 年"}.get(rng, rng)
    kind = "artists" if kind.startswith("artist") else "tracks"
    res = sp.api("GET", f"/me/top/{kind}", {"time_range": rng, "limit": min(int(limit), 50)})
    items = res.get("items", [])
    print(f"{label}最常听的{'歌手' if kind == 'artists' else '歌曲'}（Spotify 只给排名，不给次数）：")
    if not items:
        print("（暂无数据）")
    for i, it in enumerate(items, 1):
        if kind == "artists":
            print(f"{i}. {it['name']}")
        else:
            year = year_of(it.get("album", {}).get("release_date"))
            print(f"{i}. {it['name']} — {', '.join(a['name'] for a in it['artists'])}" + (f"（{year}）" if year else ""))


# ---------- 本地记录 ----------

def log(quiet=False):
    con = db()
    last = con.execute("SELECT MAX(played_at) FROM plays WHERE source='api'").fetchone()[0]
    params = {"limit": 50}
    if last:
        params["after"] = int(parse_utc(last).timestamp() * 1000)
    res = sp.api("GET", "/me/player/recently-played", params)
    added = 0
    for it in res.get("items", []):
        t = it["track"]
        played = parse_utc(it["played_at"])
        # 和导入数据去重：同一首歌 2 分钟内已有记录就跳过
        dup = con.execute("SELECT 1 FROM plays WHERE track_name=? AND played_at BETWEEN ? AND ?",
                          (t["name"], iso(played - dt.timedelta(minutes=2)), iso(played + dt.timedelta(minutes=2)))).fetchone()
        if dup:
            continue
        cur = con.execute("INSERT OR IGNORE INTO plays VALUES (?,?,?,?,?,?,?,?,?)", (
            iso(played), t.get("id"), t["name"], ", ".join(a["name"] for a in t["artists"]),
            t.get("album", {}).get("name"), year_of(t.get("album", {}).get("release_date")),
            t.get("duration_ms"), None, "api"))
        added += cur.rowcount
    con.commit()
    if not quiet:
        total = con.execute("SELECT COUNT(*) FROM plays").fetchone()[0]
        first = con.execute("SELECT MIN(played_at) FROM plays").fetchone()[0]
        since = parse_utc(first).astimezone(tz()).strftime("%Y-%m-%d") if first else "-"
        print(f"新增 {added} 条，共 {total} 条播放记录（最早 {since}）")


def import_history(paths):
    """导入 Spotify「下载个人数据」里的收听历史 JSON（扩展版或普通版都支持）。"""
    files = []
    for p in paths:
        p = os.path.expanduser(p)
        files += sorted(glob.glob(os.path.join(p, "**", "*.json"), recursive=True)) if os.path.isdir(p) else [p]
    con = db()
    added = skipped = 0
    for f in files:
        name = os.path.basename(f)
        if "Streaming_History" not in name and "StreamingHistory" not in name:
            continue
        with open(f, encoding="utf-8") as fh:
            rows = json.load(fh)
        for r in rows:
            if "ts" in r:  # 扩展版 Streaming_History_Audio_*.json
                track, artist = r.get("master_metadata_track_name"), r.get("master_metadata_album_artist_name")
                album, ms = r.get("master_metadata_album_album_name"), r.get("ms_played") or 0
                uri = r.get("spotify_track_uri") or ""
                played = parse_utc(r["ts"])
                tid = uri.split(":")[-1] if uri.startswith("spotify:track:") else None
            elif "endTime" in r:  # 普通版 StreamingHistory_music_*.json（UTC，精确到分钟）
                track, artist, album, ms = r.get("trackName"), r.get("artistName"), None, r.get("msPlayed") or 0
                played = dt.datetime.strptime(r["endTime"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
                tid = None
            else:
                continue
            if not track:  # 播客等
                skipped += 1
                continue
            dup = con.execute("SELECT 1 FROM plays WHERE track_name=? AND played_at BETWEEN ? AND ?",
                              (track, iso(played - dt.timedelta(minutes=2)), iso(played + dt.timedelta(minutes=2)))).fetchone()
            if dup:
                skipped += 1
                continue
            cur = con.execute("INSERT OR IGNORE INTO plays VALUES (?,?,?,?,?,?,?,?,?)",
                              (iso(played), tid, track, artist, album, None, None, ms, "import"))
            added += cur.rowcount
    con.commit()
    print(f"导入完成：新增 {added} 条，跳过 {skipped} 条（重复或非音乐）")


def load(con):
    rows = con.execute("SELECT played_at, track_name, artists, release_year, duration_ms, ms_played "
                       "FROM plays ORDER BY played_at").fetchall()
    out, prev_end = [], None
    for played_at, name, artists, year, dur, ms in rows:
        end = parse_utc(played_at)
        if ms is None:
            # 估算：本首结束时刻 - 上一首结束时刻，不超过歌曲长度
            dur = dur or 0
            ms = dur if prev_end is None else min(dur, max(0, int((end - prev_end).total_seconds() * 1000)))
            ms = max(ms, MIN_PLAY_MS) if dur >= MIN_PLAY_MS else ms  # 接口只记录 ≥30 秒的播放
        out.append({"end": end, "name": name, "artists": artists or "", "year": year, "ms": ms})
        prev_end = end
    return out


def period_range(period, now):
    today = now.date()
    if period in ("today", "day"):
        start = today; label = "今天"; end = today
    elif period == "yesterday":
        start = end = today - dt.timedelta(days=1); label = "昨天"
    elif period == "week":
        start = today - dt.timedelta(days=today.weekday()); end = start + dt.timedelta(days=6)
        label = f"本周（{start:%m月%d日}至{end:%m月%d日}）"
    elif period == "lastweek":
        start = today - dt.timedelta(days=today.weekday() + 7); end = start + dt.timedelta(days=6)
        label = f"上周（{start:%m月%d日}至{end:%m月%d日}）"
    elif period == "month":
        start = today.replace(day=1); end = today; label = f"{today:%Y年%m月}"
    elif period == "lastmonth":
        end = today.replace(day=1) - dt.timedelta(days=1); start = end.replace(day=1); label = f"{start:%Y年%m月}"
    elif period == "year":
        start = today.replace(month=1, day=1); end = today; label = f"{today:%Y年}"
    elif len(period) == 7 and period[4] == "-":  # YYYY-MM
        y, m = map(int, period.split("-"))
        start = dt.date(y, m, 1)
        end = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)); label = f"{y}年{m:02d}月"
    elif period == "all":
        start, end, label = dt.date(1900, 1, 1), today, "全部记录"
    else:
        sp.die("时间段可选：today yesterday week lastweek month lastmonth year all 或 YYYY-MM")
    return start, end, label


def streak(days_with_plays, today):
    d = today if today in days_with_plays else today - dt.timedelta(days=1)
    n = 0
    while d in days_with_plays:
        n += 1
        d -= dt.timedelta(days=1)
    return n


def stats(period="week", limit=10):
    con = db()
    plays = load(con)
    if not plays:
        sp.die("还没有播放记录。先运行 log（后台记录开启后会自动积累），或用 import 导入 Spotify 官方数据。")
    z = tz()
    now = dt.datetime.now(z)
    start, end, label = period_range(period, now)
    sel = [p for p in plays if start <= p["end"].astimezone(z).date() <= end]
    first_day = plays[0]["end"].astimezone(z).date()
    counted = [p for p in sel if p["ms"] >= MIN_PLAY_MS]

    print(f"【{label}】")
    if first_day > start and period != "all":
        print(f"⚠ 记录从 {first_day:%Y-%m-%d} 才开始，这段时间之前的部分没有数据")
    if not sel:
        print("这段时间没有播放记录。")
    else:
        minutes = sum(p["ms"] for p in sel) / 60000
        days = {p["end"].astimezone(z).date() for p in sel}
        print(f"收听约 {minutes:.0f} 分钟（估算）｜播放 {len(counted)} 次｜{len(days)} 天有听歌")

        tracks = Counter((p["name"], p["artists"]) for p in counted)
        print(f"\n最常听的歌：")
        for i, ((n, a), c) in enumerate(tracks.most_common(limit), 1):
            print(f"{i}. {n} — {a}｜播放 {c} 次")

        artist_ms = defaultdict(int)
        for p in sel:
            main_artist = p["artists"].split(", ")[0] if p["artists"] else "未知"
            artist_ms[main_artist] += p["ms"]
        print(f"\n最常听的歌手：")
        for i, (a, ms) in enumerate(sorted(artist_ms.items(), key=lambda x: -x[1])[:limit], 1):
            print(f"{i}. {a}｜约 {ms / 60000:.0f} 分钟")

        decades = Counter(f"{p['year'] // 10 * 10}年代" for p in counted if p["year"])
        if decades:
            total = sum(decades.values())
            print("\n歌曲年代：" + "，".join(f"{d} {c * 100 // total}%" for d, c in decades.most_common(4)))

    all_days = {p["end"].astimezone(z).date() for p in plays}
    print(f"\n连续听歌：{streak(all_days, now.date())} 天")
    print(f"（记录共 {len(plays)} 条，从 {first_day:%Y-%m-%d} 开始）")


def main(cmd, args):
    if cmd == "recent":
        recent(args[0] if args else 20)
    elif cmd == "top":
        top(args[0] if args else "tracks", args[1] if len(args) > 1 else "short")
    elif cmd == "log":
        log(quiet="--quiet" in args)
    elif cmd == "stats":
        stats(args[0] if args else "week")
    elif cmd == "import":
        if not args:
            sp.die("用法: import <Spotify 数据文件夹或 JSON 文件>")
        import_history(args)
