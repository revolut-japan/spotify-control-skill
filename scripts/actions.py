"""收藏 / 歌单增删 / 睡眠定时（仅用 Python 标准库）。

用法（经由 spotify.py 调用）:
  like [--song 搜索词]                    收藏当前歌曲（或搜到的歌）到「已点赞的歌曲」
  unlike [--song 搜索词]                  取消收藏
  add-to <歌单名> [--song 搜索词]         把当前歌曲（或搜到的歌）加到我自己的歌单
  remove-from <歌单名> [--song 搜索词]    从我自己的歌单里删掉
  sleep <分钟>                            N 分钟后暂停
  sleep end                               这首放完就暂停
  sleep status | cancel                   查看 / 取消睡眠定时
"""
import os
import subprocess
import sys
import time

import spotify as sp

SLEEP_UNIT = "spotify-sleep"
SLEEP_FILE = os.path.join(sp.CONF_DIR, "sleep_at")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spotify.py")


def split_song(args):
    """把参数拆成 (前面的部分, --song 后面的搜索词或 None)。"""
    if "--song" in args:
        i = args.index("--song")
        return " ".join(args[:i]).strip(), " ".join(args[i + 1:]).strip() or None
    return " ".join(args).strip(), None


def target_track(song_query):
    """要操作的歌：指定了搜索词就搜，否则取当前正在播放的。"""
    if song_query:
        return sp.search(song_query, "track")
    st = sp.api("GET", "/me/player/currently-playing")
    if not st or not st.get("item"):
        sp.die("现在没有在播放，请说明要操作哪首歌。")
    if st["item"].get("type") != "track":
        sp.die("当前播放的不是歌曲（可能是播客），无法操作。")
    return st["item"]


def label(t):
    return f"《{t['name']}》— {', '.join(a['name'] for a in t.get('artists', []))}"


# ---------- 收藏 ----------

def like(args, on=True):
    _, q = split_song(args)
    t = target_track(q)
    # Spotify 已把 /me/tracks 换成统一的 /me/library（旧接口对新应用返回 403）
    sp.api("PUT" if on else "DELETE", "/me/library", {"uris": t["uri"]})
    print(("已收藏到「已点赞的歌曲」：" if on else "已取消收藏：") + label(t))


# ---------- 歌单 ----------

def owned_playlist(name):
    me = sp.api("GET", "/me")
    pl = sp.find_my_playlist(name)
    owner = (pl.get("owner") or {}).get("id")
    if owner != me.get("id") and not pl.get("collaborative"):
        sp.die(f"歌单「{pl['name']}」是别人创建的，不能修改。")
    return pl


def add_to(args):
    name, q = split_song(args)
    if not name:
        sp.die("用法: add-to <歌单名> [--song 搜索词]")
    pl = owned_playlist(name)
    t = target_track(q)
    sp.api("POST", f"/playlists/{pl['id']}/items", body={"uris": [t["uri"]]})
    print(f"已把 {label(t)} 加到歌单「{pl['name']}」")


def remove_from(args):
    name, q = split_song(args)
    if not name:
        sp.die("用法: remove-from <歌单名> [--song 搜索词]")
    pl = owned_playlist(name)
    t = target_track(q)
    sp.api("DELETE", f"/playlists/{pl['id']}/items", body={"items": [{"uri": t["uri"]}]})
    print(f"已从歌单「{pl['name']}」删掉 {label(t)}（如果歌单里本来就没有这首，则无变化）")


# ---------- 睡眠定时 ----------

def local_hm(epoch):
    import datetime as dt
    import stats
    return dt.datetime.fromtimestamp(epoch, stats.tz()).strftime("%H:%M")


def systemctl(*a):
    return subprocess.run(["systemctl", *a], capture_output=True, text=True)


def sleep_cancel(quiet=False):
    active = systemctl("is-active", f"{SLEEP_UNIT}.timer").stdout.strip() == "active"
    systemctl("stop", f"{SLEEP_UNIT}.timer")
    systemctl("reset-failed", f"{SLEEP_UNIT}.service", f"{SLEEP_UNIT}.timer")
    if not quiet:
        print("已取消睡眠定时" if active else "当前没有睡眠定时")


def sleep_status():
    active = systemctl("is-active", f"{SLEEP_UNIT}.timer").stdout.strip() == "active"
    try:
        with open(SLEEP_FILE) as f:
            at = float(f.read().strip())
    except (OSError, ValueError):
        at = None
    if not active or not at or at < time.time():
        print("当前没有睡眠定时")
        return
    left = (at - time.time()) / 60
    print(f"睡眠定时进行中：约 {left:.0f} 分钟后（{local_hm(at)}）暂停")


def sleep_set(seconds, desc):
    sleep_cancel(quiet=True)
    seconds = max(1, int(seconds))
    r = subprocess.run(["systemd-run", f"--unit={SLEEP_UNIT}", f"--on-active={seconds}s",
                        "--setenv=HOME=" + os.path.expanduser("~"), "--quiet",
                        sys.executable, SCRIPT, "pause"], capture_output=True, text=True)
    if r.returncode != 0:
        sp.die("设置睡眠定时失败：" + (r.stderr.strip() or r.stdout.strip()))
    at = time.time() + seconds
    with open(SLEEP_FILE, "w") as f:
        f.write(str(at))
    print(f"好的，{desc}暂停（约 {local_hm(at)}）。说「取消睡眠定时」可以取消。")


def sleep(args):
    a = (args[0] if args else "").lower()
    if a in ("cancel", "取消", "off"):
        sleep_cancel()
    elif a in ("status", "状态", ""):
        sleep_status()
    elif a in ("end", "这首", "track"):
        st = sp.api("GET", "/me/player")
        if not st or not st.get("item") or not st.get("is_playing"):
            sp.die("现在没有在播放。")
        left = (st["item"]["duration_ms"] - (st.get("progress_ms") or 0)) / 1000
        sleep_set(left - 1.5, f"《{st['item']['name']}》放完（约 {left / 60:.1f} 分钟后）")
    else:
        try:
            minutes = float(a)
        except ValueError:
            sp.die("用法: sleep <分钟> | sleep end | sleep status | sleep cancel")
        if not 0 < minutes <= 720:
            sp.die("分钟数要在 0 到 720 之间")
        sleep_set(minutes * 60, f"{minutes:g} 分钟后")


def main(cmd, args):
    if cmd == "like":
        like(args, True)
    elif cmd == "unlike":
        like(args, False)
    elif cmd == "add-to":
        add_to(args)
    elif cmd == "remove-from":
        remove_from(args)
    elif cmd == "sleep":
        sleep(args)
