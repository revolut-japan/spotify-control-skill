"""新歌发行：查某个歌手最近的专辑/单曲，或检查常听歌手的新发行（仅用 Python 标准库）。

用搜索接口（artist:"名字" year:起-止）查发行，而不是 /artists/{id}/albums：
后者对开发模式的应用有很小的每日配额，查 30 位歌手就会被封 24 小时。
结果按歌手缓存 12 小时，进一步减少请求。
"""
import datetime as dt
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import spotify as sp

TYPE_CN = {"album": "专辑", "single": "单曲", "compilation": "合辑"}
CACHE_FILE = os.path.join(sp.CONF_DIR, "releases_cache.json")
CACHE_HOURS = 12
_cache_lock = threading.Lock()


def _load_cache():
    try:
        with open(CACHE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def search_releases(artist_name, artist_id, years_back=2):
    """用搜索接口查某歌手近几年的专辑/单曲，只保留该歌手本人的发行，按日期从新到旧、同名去重。"""
    this_year = dt.date.today().year
    q = f'artist:"{artist_name}" year:{this_year - years_back}-{this_year}'
    res = sp.api("GET", "/search", {"q": q, "type": "album", "limit": 10})
    items = [x for x in (res.get("albums") or {}).get("items", []) if x
             and any(a.get("id") == artist_id for a in x.get("artists", []))]
    seen, out = set(), []
    for x in sorted(items, key=lambda x: x.get("release_date", ""), reverse=True):
        key = x["name"].strip().lower()
        if key not in seen:
            seen.add(key)
            out.append({k: x.get(k) for k in ("name", "album_type", "release_date", "total_tracks", "uri", "external_urls")})
    return out


def cached_releases(artist_name, artist_id, years_back=2):
    key = f"{artist_id}:{years_back}"
    with _cache_lock:
        hit = _load_cache().get(key)
    if hit and time.time() - hit["at"] < CACHE_HOURS * 3600:
        return hit["items"]
    items = search_releases(artist_name, artist_id, years_back)
    with _cache_lock:
        cache = _load_cache()
        cache[key] = {"at": time.time(), "items": items}
        os.makedirs(sp.CONF_DIR, exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            json.dump(cache, f, ensure_ascii=False)
    return items


def fmt(x, artist_name=None):
    kind = TYPE_CN.get(x.get("album_type"), x.get("album_type"))
    n = x.get("total_tracks")
    who = f"{artist_name}《{x['name']}》" if artist_name else f"《{x['name']}》"
    link = (x.get("external_urls") or {}).get("spotify") or x.get("uri", "")
    return f"{x.get('release_date', '?')}  {kind}  {who}" + (f"（{n} 首）" if n and n > 1 else "") + f"\n    {link}"


def parse_date(s):
    """release_date 可能只精确到年或月；返回 (日期, 是否精确到日)。"""
    parts = (s or "1900").split("-")
    y = int(parts[0])
    m = int(parts[1]) if len(parts) > 1 else 1
    d = int(parts[2]) if len(parts) > 2 else 1
    return dt.date(y, m, d), len(parts) == 3


def new_for_artist(query, limit=8):
    artist = sp.search(query, "artist")
    rel = cached_releases(artist["name"], artist["id"])
    print(f"{artist['name']} 最近两年的发行（从新到旧）：")
    if not rel:
        print("（最近两年没有找到发行）")
    for x in rel[:int(limit)]:
        print(fmt(x))


def new_for_my_artists(days=30, artist_count=30):
    days = int(days)
    sp.access_token()  # 先刷新令牌，避免多线程同时刷新
    artists, seen = [], set()
    for rng in ("short_term", "medium_term"):
        res = sp.api("GET", "/me/top/artists", {"time_range": rng, "limit": 50})
        for a in res.get("items", []):
            if a["id"] not in seen:
                seen.add(a["id"])
                artists.append(a)
    artists = artists[:int(artist_count)]
    if not artists:
        sp.die("还没有常听歌手的数据。")

    since = dt.date.today() - dt.timedelta(days=days)
    years_back = dt.date.today().year - since.year  # 只搜窗口覆盖的年份，10 条结果更集中在近期

    def fetch(a):
        try:
            return a, cached_releases(a["name"], a["id"], years_back), None
        except sp.RateLimited as e:
            return a, [], str(e)

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch, artists))
    failed = [a["name"] for a, _, err in results if err]

    hits = []
    for a, rel, _ in results:
        for x in rel:
            d, exact = parse_date(x.get("release_date"))
            if exact and d >= since:
                hits.append((d, a["name"], x))
    hits.sort(key=lambda h: h[0], reverse=True)

    print(f"你常听的 {len(artists)} 位歌手，最近 {days} 天的新发行：")
    if not hits:
        print("（没有新发行）")
    for _, name, x in hits:
        print(fmt(x, name))
    print("\n检查的歌手：" + "、".join(a["name"] for a in artists if a["name"] not in failed))
    if failed:
        print(f"⚠ Spotify 限制了请求频率，这 {len(failed)} 位这次没查到，稍后再问一次即可：" + "、".join(failed))


def main(cmd, args):
    if not args:
        sp.die("用法: new <歌手名> [数量]  或  new --mine [天数]")
    if args[0] == "--mine":
        new_for_my_artists(args[1] if len(args) > 1 else 30)
    else:
        has_n = len(args) > 1 and args[-1].isdigit()
        new_for_artist(" ".join(args[:-1] if has_n else args), args[-1] if has_n else 8)
