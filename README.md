# spotify-control：让 Claude Code 控制你的 Spotify

一个 [Claude Code](https://claude.com/claude-code) skill。装好之后，你可以直接用中文对 Claude 说：

> 切歌 · 上一首 · 暂停 · 继续放 · 放周杰伦的晴天 · 放我的 My Love 歌单 · 大声点 · 音量调到 30 · 随机播放 · 单曲循环 · 下一首放 xxx · 现在放的是什么 · 切到电脑上放
>
> 我这周听了多久 · 这个月最常听哪首 · 连续听了几天 · 我最近听了什么 · 最近半年最常听哪些歌手
>
> 周杰伦出新歌了吗 · 我常听的歌手最近有没有新歌
>
> 收藏这首 · 把这首加到 My Love · 30 分钟后停 · 这首放完就停

Claude 会调用本 skill，通过 Spotify 官方 Web API 控制你**手机 / 电脑 / 音箱上正在运行的 Spotify**。

- 只用 Python 3 标准库，不需要 `pip install` 任何东西
- 使用 PKCE 授权，**不需要 Client Secret**
- 支持在**没有浏览器的服务器 / VPS** 上使用（授权时在手机上点一下同意即可）
- 令牌自动续期，授权一次长期可用

---

## 目录

1. [准备条件](#1-准备条件)
2. [安装 skill](#2-安装-skill)
3. [创建 Spotify 开发者应用](#3-创建-spotify-开发者应用)
4. [填写 Client ID](#4-填写-client-id)
5. [授权（三选一）](#5-授权三选一)
6. [验证是否成功](#6-验证是否成功)
7. [使用方法](#7-使用方法)
8. [命令行参考](#8-命令行参考)
9. [聆听数据与统计](#9-聆听数据与统计)
10. [常见问题](#10-常见问题)
11. [文件位置与安全](#11-文件位置与安全)

---

## 1. 准备条件

| 条件 | 说明 |
|---|---|
| **Spotify Premium** | Spotify 只对 Premium 账号开放播放控制 API。免费账号只能查看「正在播放」，不能切歌、暂停。 |
| **Python 3.8+** | 运行 `python3 --version` 检查。macOS / 大多数 Linux 自带。 |
| **Claude Code** | 已安装并能正常使用。 |
| **一个正在运行的 Spotify 客户端** | 手机、电脑、网页版、音箱都行。API 只能控制「已经开着」的客户端。 |

## 2. 安装 skill

Claude Code 会自动加载 `~/.claude/skills/` 下的 skill。把本仓库克隆到那里即可：

```bash
mkdir -p ~/.claude/skills
git clone https://github.com/revolut-japan/spotify-control-skill.git ~/.claude/skills/spotify-control
```

> 文件夹名必须是 `spotify-control`（和 `SKILL.md` 里的 `name` 一致）。
> 如果只想给某个项目用，也可以克隆到项目里的 `.claude/skills/spotify-control`。

以后更新：

```bash
cd ~/.claude/skills/spotify-control && git pull
```

## 3. 创建 Spotify 开发者应用

这一步是为了拿到一个 **Client ID**，让脚本有资格调用 Spotify API。只需做一次。

1. 用浏览器打开 <https://developer.spotify.com/dashboard>，用你的 Spotify 账号登录。
   第一次进入可能需要同意开发者条款、验证邮箱。
2. 点 **Create app**（创建应用），按下表填写：

   | 字段 | 填什么 |
   |---|---|
   | App name | 随便，例如 `my-claude-player` |
   | App description | 随便，例如 `Control Spotify from Claude Code` |
   | Website | 留空 |
   | **Redirect URIs** | **`http://127.0.0.1:8888/callback`**，填好后**一定要点旁边的 Add** |
   | Which API/SDKs are you planning to use? | 勾选 **Web API** |

3. 勾选同意条款，点 **Save**。
4. 进入应用页面 → **Settings**（设置），复制 **Client ID**（32 位字母数字）。

> ⚠️ **Redirect URI 必须一字不差**是 `http://127.0.0.1:8888/callback`：
> - 不能写 `localhost`（Spotify 已不再允许 `localhost`，只认 `127.0.0.1`）
> - 不能写服务器公网 IP（Spotify 只允许 `127.0.0.1` 使用 http，其它地址必须 https）
> - 在 VPS 上用也照样填 `127.0.0.1`，原因见下文授权方式 B / C
>
> 🔒 页面上还有个 **Client Secret（客户端密钥）**——本 skill **用不到它**，不要复制、不要发给任何人。如果不小心泄露了，点「Rotate client secret / 轮换客户端密钥」作废即可，不影响本 skill。

## 4. 填写 Client ID

二选一：

**方式 1：写进配置文件（推荐，长期有效）**

```bash
mkdir -p ~/.config/spotify-control
echo '{"client_id": "把你的ClientID粘贴在这里"}' > ~/.config/spotify-control/config.json
```

**方式 2：环境变量**

```bash
export SPOTIFY_CLIENT_ID=把你的ClientID粘贴在这里
# 想永久生效就把这行加到 ~/.bashrc 或 ~/.zshrc
```

## 5. 授权（三选一）

授权 = 用你的 Spotify 账号同意「允许这个应用控制我的播放」。只需做一次，之后令牌会自动续期。

先确定 skill 路径，下面的命令都用它：

```bash
S=~/.claude/skills/spotify-control/scripts/spotify.py
```

### 方式 A：在自己的电脑上（有浏览器）

```bash
python3 $S auth
```

浏览器会自动打开 → 登录并点 **同意（Agree）** → 页面显示「授权完成」→ 完成。

### 方式 B：在 VPS / 服务器上，手动粘贴网址（最简单）

```bash
python3 $S auth --manual
```

1. 终端会打印一个 `https://accounts.spotify.com/authorize?...` 链接，**复制到你手机或电脑的浏览器**打开。
2. 点 **同意（Agree）**。
3. 浏览器会跳到 `http://127.0.0.1:8888/callback?code=...`，显示**「无法连上这个网站 / 拒绝连接」——这是正常的**。
   （因为 127.0.0.1 指的是你手机/电脑自己，那里没有程序在等；我们只需要地址栏里的 `code`。）
4. 把**地址栏里的完整网址**复制，粘贴回 VPS 终端，回车。
5. 看到「授权成功」即完成。

### 方式 C：让 Claude 帮你授权（不用碰终端）

直接对 Claude 说「帮我授权 Spotify」。Claude 会：

1. 运行 `spotify.py auth-url`，把授权链接发给你；
2. 你在浏览器打开、点同意，把跳转后打不开的那个网址发回给 Claude；
3. Claude 运行 `spotify.py auth-finish '<网址>'` 完成授权。

> 也可以自己用这两条命令分两步完成，适合脚本化。

### 方式 D：SSH 端口转发（VPS 用户的另一种选择）

在**自己电脑**上：

```bash
ssh -L 8888:127.0.0.1:8888 用户名@你的VPS地址
```

在这个 SSH 会话里运行 `python3 $S auth`，把打印的链接在自己电脑的浏览器打开并同意，回调会通过隧道直接送到 VPS，自动完成。

## 6. 验证是否成功

1. 在手机或电脑上打开 Spotify，**随便播放一首歌**。
2. 运行：

```bash
python3 $S status      # 应显示正在播放的歌名、设备、音量
python3 $S playlists   # 应列出你自己的歌单
python3 $S next        # 你的 Spotify 应切到下一首
```

三条都正常 = 配置完成 🎉

## 7. 使用方法

打开 Claude Code，直接说：

| 你说 | Claude 做什么 |
|---|---|
| 切歌 / 下一首 / 跳过 | 下一首 |
| 上一首 | 上一首 |
| 暂停 / 继续 | 暂停 / 继续 |
| 放周杰伦的晴天 | 搜索并播放这首歌 |
| 我有哪些歌单 | 列出你的歌单 |
| 放我的 My Love 歌单 | 在**你自己的**歌单里找并播放 |
| 放个 lo-fi 学习歌单 | 在 Spotify **全网**搜索歌单并播放 |
| （直接发一个 Spotify 分享链接） | 播放链接里的歌曲 / 歌单 / 专辑 |
| 大声点 / 小声点 / 音量 30 | 调音量（不说数值默认 ±10） |
| 随机播放 / 单曲循环 / 关闭循环 | 设置播放模式 |
| 下一首放 xxx | 加入播放队列 |
| 现在放的是什么 | 显示当前曲目、进度、设备 |
| 切到电脑上放 | 列出设备并切换 |

## 8. 命令行参考

脚本也可以脱离 Claude 单独使用：

```
spotify.py auth                     首次授权（本机浏览器）
spotify.py auth --manual            在无浏览器的服务器上授权：手动粘贴回调网址
spotify.py auth-url                 两步授权第 1 步：打印授权链接
spotify.py auth-finish <回调网址>   两步授权第 2 步：完成授权
spotify.py status                   当前播放
spotify.py play                     继续播放
spotify.py play <搜索词>            搜索歌曲并播放第一首
spotify.py play --playlist <词>     全网搜索歌单并播放
spotify.py play --album <词>        搜索专辑并播放
spotify.py play --artist <词>       搜索歌手并播放
spotify.py play --mine <名字>       播放我自己的歌单（模糊匹配）
spotify.py play <Spotify链接或URI>  播放分享链接
spotify.py playlists                列出我的歌单
spotify.py pause | toggle           暂停 / 切换播放暂停
spotify.py next | prev              下一首 / 上一首
spotify.py volume <0-100|+N|-N>     音量
spotify.py shuffle <on|off>         随机播放
spotify.py repeat <off|track|context>  循环模式
spotify.py seek <秒>                跳转
spotify.py queue <搜索词>           加入队列
spotify.py devices                  列出设备
spotify.py recent [数量]            最近播放（最多 50 首）
spotify.py top [tracks|artists] [short|medium|long]  官方最常听排行
spotify.py stats [时间段]           本地统计（today yesterday week lastweek month lastmonth year all YYYY-MM）
spotify.py log                      记录最近播放到本地（建议定时运行）
spotify.py import <文件夹或JSON>    导入 Spotify 官方下载的收听历史
spotify.py like [--song 搜索词]     收藏当前（或搜到的）歌；unlike 取消收藏
spotify.py add-to <歌单> [--song 词]       把当前（或搜到的）歌加到我的歌单
spotify.py remove-from <歌单> [--song 词]  从我的歌单删掉
spotify.py sleep <分钟|end|status|cancel>  睡眠定时（end = 这首放完就停）
spotify.py new <歌手名> [数量]      某歌手最近两年的专辑/单曲
spotify.py new --mine [天数]        常听的约 30 位歌手最近 N 天（默认 30）的新发行
spotify.py transfer <设备名或ID>    切换播放设备
```

## 9. 聆听数据与统计

Spotify App 里的「聆听统计资料」（每月分钟数、连续天数、播放次数）**没有开放 API**。本 skill 用两种方式补上：

| 功能 | 来源 | 说明 |
|---|---|---|
| `recent` 最近播放 | Spotify 接口 | 只有最近 50 首，且只含听了 30 秒以上的歌 |
| `top` 最常听排行 | Spotify 接口 | 最近 4 周 / 6 个月 / 1 年，**只有名次没有次数** |
| `stats` 分钟数、播放次数、连续天数、年代分布 | **本地记录** | 需要定时运行 `log` 积累，只覆盖开始记录之后 |

### 开启自动记录

**Linux（systemd）**：新建 `/etc/systemd/system/spotify-history-log.service`：

```ini
[Unit]
Description=Record Spotify recently played tracks into local history

[Service]
Type=oneshot
Environment=HOME=/root
ExecStart=/usr/bin/python3 /root/.claude/skills/spotify-control/scripts/spotify.py log --quiet
```

再新建 `/etc/systemd/system/spotify-history-log.timer`：

```ini
[Unit]
Description=Record Spotify listening history every 20 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=20min
Persistent=true

[Install]
WantedBy=timers.target
```

然后启用：

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now spotify-history-log.timer
```

不是用 root 运行的话，把 `HOME` 和脚本路径改成你自己的。

**macOS / 其它**：运行 `crontab -e`，加一行：

```
*/20 * * * * /usr/bin/python3 $HOME/.claude/skills/spotify-control/scripts/spotify.py log --quiet
```

记录保存在 `~/.config/spotify-control/history.db`（SQLite）。

### 统计口径

- **播放次数**：只算听了 30 秒以上的，和 Spotify 规则一致。
- **收听分钟数**：接口不提供实际收听时长，按「歌曲时长」和「与上一首的间隔」取较小值估算，会和 App 里的数字有出入。导入的官方数据有精确时长，直接使用。
- **时区**：默认 `Asia/Hong_Kong`（UTC+8）。其它时区在 `config.json` 里加 `"timezone": "Asia/Tokyo"` 之类即可。

### 导入以前的历史

1. 打开 <https://www.spotify.com/account/privacy/>，在「下载你的数据」里勾选 **扩展的串流历史记录（Extended streaming history）**，提交申请。
2. Spotify 会在几天到 30 天内发邮件，下载并解压。
3. 把解压后的文件夹放到运行 skill 的机器上，运行：

```bash
python3 ~/.claude/skills/spotify-control/scripts/spotify.py import ~/my_spotify_data
```

已存在的记录会自动去重，可以重复导入。

### 新歌发行

- `new 歌手名`：列出该歌手最近两年的专辑和单曲，从新到旧，附 Spotify 链接。
- `new --mine`：根据你「最常听的歌手」排行（最近 4 周 + 6 个月，约 30 位），列出最近 30 天的新发行。不需要额外授权。

限制：

- 发行数据来自 Spotify 搜索，每位歌手最多取 10 条，偶尔会漏掉个别发行；歌手只是客串（feat.）的歌不会列出。
- 结果缓存 12 小时（`~/.config/spotify-control/releases_cache.json`）。
- 没有改用「歌手专辑」接口，是因为开发模式的 Spotify 应用在这个接口上有很小的每日配额，一次查 30 位歌手就会被限制 24 小时。

## 10. 常见问题

**Q：打开授权链接显示 `INVALID_CLIENT: Invalid redirect URI`**
应用里的 Redirect URI 没加上或写错了。回到 Dashboard → 你的应用 → Settings → Edit，确认有 `http://127.0.0.1:8888/callback`（注意点了 **Add** 再点 **Save**）。

**Q：授权后浏览器显示「无法连上这个网站 / ERR_CONNECTION_REFUSED」**
在 VPS 上授权时这是**正常的**，把地址栏的完整网址复制回来即可（见方式 B / C）。

**Q：睡眠定时在 macOS 上能用吗？**
目前用的是 Linux 的 `systemd-run`，macOS 上不可用。

**Q：加歌单时提示「是别人创建的，不能修改」**
Spotify 只允许修改你自己创建的、或设为协作的歌单。

**Q：提示「Spotify 请求太频繁，被暂时限制了」**
开发模式的 Spotify 应用有请求配额。短时间限制会自动等待重试；较长的限制等提示的时间过去即可，播放控制一般不受影响。

**Q：提示「没有活动的播放设备」**
Spotify API 只能控制正在运行的客户端。打开手机/电脑上的 Spotify 随便播一下；或者运行 `devices` 查看设备后用 `transfer 设备名` 指定。

**Q：提示「需要 Premium 账号」**
Spotify 的播放控制接口只对 Premium 开放，这是 Spotify 的限制，无法绕过。

**Q：提示「当前授权缺少这项权限，需要重新授权」**
旧版本授权时权限较少（例如没有读取歌单的权限）。重新走一遍第 5 步即可。

**Q：提示「令牌无效，请重新运行 auth」**
令牌被撤销（例如你在 Spotify 账号设置里移除了这个应用）。重新授权即可。

**Q：提示「state 不匹配」**
用的不是最新一次生成的授权链接跳转来的网址。重新运行 `auth-url` / `auth --manual` 生成新链接再试。

**Q：「放我的 xxx 歌单」找不到**
运行 `playlists` 看看歌单的准确名字。如果名字匹配到多个，会列出候选让你选。「Liked Songs / 已点赞的歌曲」不是普通歌单，目前不支持按名字播放。

**Q：Claude 没有使用这个 skill**
确认文件夹在 `~/.claude/skills/spotify-control/SKILL.md`，然后重开一个 Claude Code 会话。也可以直接说「用 spotify-control skill 切歌」。

## 11. 文件位置与安全

| 文件 | 内容 | 在仓库里吗 |
|---|---|---|
| `~/.claude/skills/spotify-control/` | skill 本体（本仓库） | ✅ |
| `~/.config/spotify-control/config.json` | 你的 Client ID | ❌ 不在 |
| `~/.config/spotify-control/token.json` | 访问令牌 / 刷新令牌（权限 600） | ❌ 不在 |
| `~/.config/spotify-control/history.db` | 你的收听记录 | ❌ 不在 |

- 令牌只保存在你自己的机器上，脚本只与 `accounts.spotify.com` 和 `api.spotify.com` 通信。
- 申请的权限仅限：读取/控制播放状态、读取当前播放、读取你的（含私密和协作）歌单、读取最近播放、读取最常听排行、读取和修改「已点赞的歌曲」、修改你自己的歌单。**不能**访问你的付款信息，也不能修改别人的歌单。
- 想彻底撤销：打开 <https://www.spotify.com/account/apps/>，移除这个应用，再删除 `~/.config/spotify-control/`。
- **不要**把 `token.json` 或 Client Secret 提交到 Git 或发给别人。

