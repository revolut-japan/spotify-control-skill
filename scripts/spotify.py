#!/usr/bin/env python3
"""Spotify 播放控制 CLI（仅用 Python 标准库）。

用法:
  spotify.py auth                     首次授权（浏览器登录，PKCE，无需 client secret）
  spotify.py auth --manual            在无浏览器的服务器/VPS 上授权：手动粘贴回调网址
  spotify.py auth-url                 两步授权第 1 步：打印授权链接（适合由 Claude 代为操作）
  spotify.py auth-finish <回调网址>   两步授权第 2 步：用浏览器跳转后的网址完成授权
  spotify.py status                   当前播放
  spotify.py play [搜索词]            继续播放；带搜索词则搜索并播放第一首
  spotify.py play --playlist 词       搜索歌单并播放
  spotify.py play --album 词          搜索专辑并播放
  spotify.py play --mine 名字         播放「我自己的」歌单（名字模糊匹配）
  spotify.py play <Spotify链接或URI>  直接播放分享链接里的歌曲/歌单/专辑/歌手
  spotify.py playlists                列出我自己创建/收藏的歌单
  spotify.py pause                    暂停
  spotify.py toggle                   播放/暂停切换
  spotify.py next | prev              下一首 / 上一首
  spotify.py volume <0-100|+N|-N>     设置/调整音量
  spotify.py shuffle <on|off>         随机播放
  spotify.py repeat <off|track|context>
  spotify.py seek <秒>                跳转到指定秒数
  spotify.py queue <搜索词>           把搜到的第一首加入队列
  spotify.py devices                  列出可用设备
  spotify.py recent [数量]            最近播放（最多 50 首，带时间）
  spotify.py top [tracks|artists] [short|medium|long]  最常听排行（4 周 / 6 个月 / 1 年）
  spotify.py stats [时间段]           本地统计：收听分钟、播放次数、最常听、连续天数、年代
                                      时间段: today yesterday week lastweek month lastmonth year all YYYY-MM
  spotify.py new <歌手名> [数量]      某歌手最近的专辑/单曲（从新到旧）
  spotify.py new --mine [天数]        常听歌手最近 N 天（默认 30）的新发行
  spotify.py like [--song 搜索词]     收藏当前（或搜到的）歌到「已点赞的歌曲」；unlike 取消
  spotify.py add-to <歌单> [--song 词]       把当前（或搜到的）歌加到我的歌单
  spotify.py remove-from <歌单> [--song 词]  从我的歌单删掉
  spotify.py sleep <分钟|end|status|cancel>  睡眠定时：N 分钟后 / 这首放完 暂停
  spotify.py log                      把最近播放存进本地记录（建议每 20 分钟自动运行）
  spotify.py import <文件夹或JSON>    导入 Spotify「下载个人数据」里的收听历史
  spotify.py transfer <设备名或ID>    把播放切到某个设备

配置:
  环境变量 SPOTIFY_CLIENT_ID（或 ~/.config/spotify-control/config.json 里的 client_id）
  令牌保存在 ~/.config/spotify-control/token.json
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

CONF_DIR = os.path.expanduser("~/.config/spotify-control")
TOKEN_FILE = os.path.join(CONF_DIR, "token.json")
CONFIG_FILE = os.path.join(CONF_DIR, "config.json")
REDIRECT_URI = os.environ.get("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback")
SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing "
          "playlist-read-private playlist-read-collaborative user-read-recently-played user-top-read "
          "user-library-read user-library-modify playlist-modify-public playlist-modify-private")
API = "https://api.spotify.com/v1"


def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def client_id():
    cid = os.environ.get("SPOTIFY_CLIENT_ID")
    if not cid and os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            cid = json.load(f).get("client_id")
    if not cid:
        die("缺少 SPOTIFY_CLIENT_ID。请先在 https://developer.spotify.com/dashboard 创建应用，"
            f"Redirect URI 填 {REDIRECT_URI}，然后 export SPOTIFY_CLIENT_ID=... 再运行 auth。")
    return cid


def save_token(tok):
    os.makedirs(CONF_DIR, exist_ok=True)
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    with open(TOKEN_FILE, "w") as f:
        json.dump(tok, f)
    os.chmod(TOKEN_FILE, 0o600)


def token_request(data):
    req = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=urllib.parse.urlencode(data).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        die(f"获取令牌失败: {e.code} {e.read().decode(errors='replace')}")


def auth(manual=False):
    cid = client_id()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": cid, "response_type": "code", "redirect_uri": REDIRECT_URI,
        "scope": SCOPES, "code_challenge_method": "S256", "code_challenge": challenge, "state": state,
    })
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("授权完成，可以关闭此页面。".encode())

        def log_message(self, *a):
            pass

    print("请在浏览器中打开以下链接完成授权：\n" + url + "\n")
    if manual:
        # 无图形界面的服务器（VPS）：浏览器跳转到 127.0.0.1 会打不开，这是正常的，
        # 把地址栏里的完整网址复制回来即可。
        print("授权后浏览器会跳到一个打不开的 http://127.0.0.1:8888/callback?code=... 页面，")
        pasted = input("请把地址栏里的完整网址粘贴到这里并回车：\n> ").strip()
        q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
        result.update({k: v[0] for k, v in q.items()})
    else:
        parsed = urllib.parse.urlparse(REDIRECT_URI)
        server = http.server.HTTPServer((parsed.hostname, parsed.port or 80), Handler)
        webbrowser.open(url)
        while "code" not in result and "error" not in result:
            server.handle_request()
    if result.get("error") or result.get("state") != state:
        die(f"授权失败: {result.get('error', 'state 不匹配')}")
    tok = token_request({
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": REDIRECT_URI,
        "client_id": cid, "code_verifier": verifier,
    })
    save_token(tok)
    print("授权成功，令牌已保存到", TOKEN_FILE)


PENDING_FILE = os.path.join(CONF_DIR, "pending_auth.json")


def auth_url():
    cid = client_id()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(PENDING_FILE, "w") as f:
        json.dump({"verifier": verifier, "state": state}, f)
    os.chmod(PENDING_FILE, 0o600)
    print("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": cid, "response_type": "code", "redirect_uri": REDIRECT_URI,
        "scope": SCOPES, "code_challenge_method": "S256", "code_challenge": challenge, "state": state,
    }))


def auth_finish(pasted):
    if not os.path.exists(PENDING_FILE):
        die("没有待完成的授权，请先运行 auth-url")
    with open(PENDING_FILE) as f:
        pend = json.load(f)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query).items()}
    if q.get("error"):
        die("授权被拒绝: " + q["error"])
    if q.get("state") != pend["state"]:
        die("state 不匹配：这个网址不是最新一次 auth-url 生成的链接跳转来的，请重新运行 auth-url")
    tok = token_request({
        "grant_type": "authorization_code", "code": q["code"], "redirect_uri": REDIRECT_URI,
        "client_id": client_id(), "code_verifier": pend["verifier"],
    })
    save_token(tok)
    os.remove(PENDING_FILE)
    print("授权成功，权限:", tok.get("scope"))


def access_token():
    if not os.path.exists(TOKEN_FILE):
        die("尚未授权，请先运行: spotify.py auth")
    with open(TOKEN_FILE) as f:
        tok = json.load(f)
    if time.time() >= tok.get("expires_at", 0):
        new = token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                             "client_id": client_id()})
        new.setdefault("refresh_token", tok["refresh_token"])
        save_token(new)
        tok = new
    return tok["access_token"]


class RateLimited(Exception):
    pass


def api(method, path, params=None, body=None, _retry=True):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else (b"" if method in ("PUT", "POST") else None)
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + access_token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read().strip()
            try:
                return json.loads(raw) if raw else None
            except ValueError:  # 控制类接口有时返回非 JSON 的空白/文本，视为成功
                return None
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        if e.code == 429:
            wait = int(e.headers.get("Retry-After") or 5)
            if _retry and wait <= 15:
                time.sleep(wait)
                return api(method, path, params, body, _retry=False)
            raise RateLimited(f"Spotify 请求太频繁，被暂时限制了，大约 {wait} 秒后再试。")
        if e.code == 404 and ("NO_ACTIVE_DEVICE" in text or "No active device" in text):
            die("没有活动的播放设备：请先在手机/电脑上打开 Spotify 播放一下，或用 devices + transfer 指定设备。")
        if e.code == 403 and "scope" in text.lower():
            die("当前授权缺少这项权限，需要重新授权（auth-url → 浏览器同意 → auth-finish <网址>）。")
        if e.code == 403 and "PREMIUM" in text.upper():
            die("Spotify 播放控制 API 需要 Premium 账号。")
        if e.code == 401:
            die("令牌无效，请重新运行: spotify.py auth")
        die(f"Spotify API 错误 {e.code}: {text}")


def fmt_ms(ms):
    s = ms // 1000
    return f"{s // 60}:{s % 60:02d}"


def status():
    st = api("GET", "/me/player")
    if not st or not st.get("item"):
        print("当前没有在播放。")
        return
    it = st["item"]
    artists = ", ".join(a["name"] for a in it.get("artists", [])) or it.get("show", {}).get("name", "")
    album = it.get("album", {}).get("name", "")
    print(f"{'▶ 播放中' if st['is_playing'] else '⏸ 已暂停'}: {it['name']} — {artists}" + (f"《{album}》" if album else ""))
    print(f"进度 {fmt_ms(st.get('progress_ms') or 0)} / {fmt_ms(it.get('duration_ms', 0))}")
    dev = st.get("device") or {}
    print(f"设备 {dev.get('name')} | 音量 {dev.get('volume_percent')}% | 随机 {'开' if st.get('shuffle_state') else '关'} | 循环 {st.get('repeat_state')}")


def search(q, kind):
    res = api("GET", "/search", {"q": q, "type": kind, "limit": 1})
    items = (res.get(kind + "s") or {}).get("items") or []
    items = [i for i in items if i]
    if not items:
        die(f"没有找到「{q}」")
    return items[0]


def my_playlists():
    out, url = [], "/me/playlists"
    params = {"limit": 50}
    while True:
        res = api("GET", url, params)
        out += [p for p in res.get("items", []) if p]
        nxt = res.get("next")
        if not nxt:
            return out
        url, params = nxt.replace(API, "").split("?")[0], dict(urllib.parse.parse_qsl(nxt.split("?", 1)[1]))


def list_playlists():
    pls = my_playlists()
    if not pls:
        print("你还没有歌单。")
    for p in pls:
        owner = (p.get("owner") or {}).get("display_name") or ""
        total = (p.get("tracks") or p.get("items") or {}).get("total", "?")
        print(f"- {p['name']}  ({total} 首, 创建者 {owner})")


def find_my_playlist(name):
    pls = my_playlists()
    key = name.strip().lower()
    exact = [p for p in pls if p["name"].strip().lower() == key]
    part = [p for p in pls if key in p["name"].lower()]
    hits = exact or part
    if not hits:
        die(f"你的歌单里没有名字包含「{name}」的。你的歌单有：" + "、".join(p["name"] for p in pls))
    if len(hits) > 1 and not exact:
        die(f"有多个歌单匹配「{name}」，请说得更具体：" + "、".join(p["name"] for p in hits))
    return hits[0]


def parse_spotify_link(text):
    """把 open.spotify.com 链接或 spotify:xxx:id 转成 URI；不是链接则返回 None。"""
    t = text.strip()
    if t.startswith("spotify:"):
        return t
    if "open.spotify.com/" in t:
        parts = [x for x in urllib.parse.urlparse(t).path.split("/") if x and not x.startswith("intl-")]
        if len(parts) >= 2:
            return f"spotify:{parts[0]}:{parts[1]}"
    return None


def play(args):
    uri = parse_spotify_link(args[0]) if len(args) == 1 else None
    if uri:
        body = {"uris": [uri]} if uri.split(":")[1] in ("track", "episode") else {"context_uri": uri}
        api("PUT", "/me/player/play", body=body)
        print("开始播放链接内容")
        time.sleep(0.6)
        status()
        return
    if args and args[0] == "--mine":
        pl = find_my_playlist(" ".join(args[1:]))
        api("PUT", "/me/player/play", body={"context_uri": pl["uri"]})
        print(f"开始播放你的歌单：{pl['name']}")
        time.sleep(0.6)
        status()
        return
    if not args:
        api("PUT", "/me/player/play")
        print("继续播放")
    elif args[0] in ("--playlist", "--album", "--artist"):
        kind = args[0][2:]
        item = search(" ".join(args[1:]), kind)
        api("PUT", "/me/player/play", body={"context_uri": item["uri"]})
        print(f"开始播放{ {'playlist': '歌单', 'album': '专辑', 'artist': '歌手'}[kind] }：{item['name']}")
    else:
        item = search(" ".join(args), "track")
        api("PUT", "/me/player/play", body={"uris": [item["uri"]]})
        print(f"开始播放：{item['name']} — {', '.join(a['name'] for a in item['artists'])}")
    time.sleep(0.6)
    status()


def devices():
    devs = api("GET", "/me/player/devices").get("devices", [])
    if not devs:
        print("没有可用设备，请先打开 Spotify 客户端。")
    for d in devs:
        print(f"{'*' if d['is_active'] else ' '} {d['name']} ({d['type']}) id={d['id']} 音量={d.get('volume_percent')}")
    return devs


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "auth":
        auth(manual="--manual" in args)
    elif cmd == "auth-url":
        auth_url()
    elif cmd == "auth-finish":
        auth_finish(" ".join(args))
    elif cmd == "playlists":
        list_playlists()
    elif cmd == "status":
        status()
    elif cmd == "play":
        play(args)
    elif cmd == "pause":
        api("PUT", "/me/player/pause"); print("已暂停")
    elif cmd == "toggle":
        st = api("GET", "/me/player")
        if st and st.get("is_playing"):
            api("PUT", "/me/player/pause"); print("已暂停")
        else:
            play([])
    elif cmd in ("next", "prev"):
        api("POST", "/me/player/" + ("next" if cmd == "next" else "previous"))
        time.sleep(0.6)
        status()
    elif cmd == "volume":
        if not args:
            die("用法: volume <0-100|+N|-N>")
        v = args[0]
        if v[0] in "+-":
            cur = (api("GET", "/me/player") or {}).get("device", {}).get("volume_percent") or 0
            v = cur + int(v)
        v = max(0, min(100, int(v)))
        api("PUT", "/me/player/volume", {"volume_percent": v}); print(f"音量 {v}%")
    elif cmd == "shuffle":
        on = (args or ["on"])[0].lower() in ("on", "true", "1", "开")
        api("PUT", "/me/player/shuffle", {"state": str(on).lower()}); print("随机播放", "开" if on else "关")
    elif cmd == "repeat":
        mode = (args or ["context"])[0]
        if mode not in ("off", "track", "context"):
            die("用法: repeat <off|track|context>")
        api("PUT", "/me/player/repeat", {"state": mode}); print("循环模式", mode)
    elif cmd == "seek":
        api("PUT", "/me/player/seek", {"position_ms": int(float(args[0]) * 1000)}); print(f"跳转到 {args[0]} 秒")
    elif cmd == "queue":
        item = search(" ".join(args), "track")
        api("POST", "/me/player/queue", {"uri": item["uri"]})
        print(f"已加入队列：{item['name']} — {', '.join(a['name'] for a in item['artists'])}")
    elif cmd in ("like", "unlike", "add-to", "remove-from", "sleep"):
        import actions
        actions.main(cmd, args)
    elif cmd == "new":
        import releases
        releases.main(cmd, args)
    elif cmd in ("recent", "top", "log", "stats", "import"):
        import stats
        stats.main(cmd, args)
    elif cmd == "devices":
        devices()
    elif cmd == "transfer":
        target = " ".join(args).lower()
        devs = api("GET", "/me/player/devices").get("devices", [])
        match = next((d for d in devs if d["id"] == target or target in d["name"].lower()), None)
        if not match:
            die("找不到该设备，可用设备：" + ", ".join(d["name"] for d in devs))
        api("PUT", "/me/player", body={"device_ids": [match["id"]], "play": True})
        print("已切换到", match["name"])
    else:
        die(f"未知命令: {cmd}\n" + __doc__)


if __name__ == "__main__":
    try:
        main()
    except RateLimited as e:
        die(str(e))
