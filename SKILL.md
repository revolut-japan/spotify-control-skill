---
name: spotify-control
description: 控制 Spotify 播放并查看聆听数据：播放/暂停、下一首/上一首（切歌）、搜索并播放歌曲/歌单/专辑、调音量、随机/循环、加入队列、查看正在播放、切换播放设备。只要用户提到 Spotify 或想听歌、切歌、换一首、跳过这首、暂停音乐、大声点/小声点、放某首歌或某个歌单、"现在放的是什么"，或问「我这周听了多久」「最近听了什么」「最常听谁」「连续听了几天」「xx 出新歌了吗」「我常听的歌手有没有新歌」，或说「收藏这首」「加到 xx 歌单」「30 分钟后停」「这首放完就停」，就使用这个 skill，即使没有明确说 "Spotify"。
---

# Spotify 播放控制

通过 Spotify Web API 控制用户的 Spotify 播放。所有操作都由 `scripts/spotify.py` 完成（只依赖 Python 3 标准库）。

```bash
python3 <本skill目录>/scripts/spotify.py <命令> [参数]
```

## 命令对照

| 用户说的话 | 命令 |
|---|---|
| 现在放的是什么 / 播放状态 | `status` |
| 播放、继续 | `play` |
| 放一首「晴天」/ 放周杰伦的晴天 | `play 晴天 周杰伦` |
| 放**我自己的**歌单「xxx」/ 放我的 xxx 歌单 | `play --mine xxx` |
| 我有哪些歌单 | `playlists` |
| 发来一个 Spotify 链接（open.spotify.com/... 或 spotify:...） | `play <链接>` |
| 放某个（网上公开的）歌单 / 专辑 / 歌手 | `play --playlist 词`、`play --album 词`、`play --artist 词` |
| 暂停 / 停一下 | `pause` |
| 暂停或继续（不确定当前状态时） | `toggle` |
| 下一首、切歌、跳过、换一首 | `next` |
| 上一首、回到刚才那首 | `prev` |
| 音量调到 50 / 大声点 / 小声点 | `volume 50`、`volume +10`、`volume -10` |
| 随机播放开/关 | `shuffle on` / `shuffle off` |
| 单曲循环 / 列表循环 / 关闭循环 | `repeat track` / `repeat context` / `repeat off` |
| 跳到 1 分 30 秒 | `seek 90` |
| 下一首放 xxx / 加到队列 | `queue xxx` |
| 有哪些设备 / 切到电脑上放 | `devices`，然后 `transfer 设备名` |
| 我这周/这个月/今天听了多久、播放几次、连续听了几天、最常听哪首 | `stats week` / `stats month` / `stats today`（另有 `yesterday lastweek lastmonth year all YYYY-MM`） |
| 我最近听了什么 | `recent 20` |
| 我最近最常听的歌 / 歌手（官方排行） | `top tracks short`、`top artists medium`（short=4 周，medium=6 个月，long=1 年） |
| 导入 Spotify 官方下载的数据 | `import <文件夹或 JSON 路径>` |
| 收藏这首 / 点赞 / 取消收藏 | `like`、`unlike`（指定别的歌：`like --song 晴天 周杰伦`） |
| 把这首加到 My Love / 从 xx 歌单删掉这首 | `add-to My Love`、`remove-from My Love`（指定别的歌加 `--song 搜索词`） |
| 30 分钟后停 / 睡眠定时 | `sleep 30` |
| 这首放完就停 | `sleep end` |
| 还有多久停 / 取消定时 | `sleep status`、`sleep cancel` |
| 某歌手出新歌了吗 / 最新专辑是什么 | `new 歌手名`（可加数量，如 `new 周杰伦 5`） |
| 我常听的歌手最近有没有新歌 | `new --mine`（默认最近 30 天，可写 `new --mine 7`） |

`remove-from` 会改动用户的歌单，用户没有明确说是哪个歌单、哪首歌时先确认。只能修改用户自己创建（或协作）的歌单。

`sleep` 用 systemd 定时器实现（单元名 `spotify-sleep`），需要在 Linux 上以有权限运行 `systemd-run` 的用户运行；同一时间只有一个定时，新的会覆盖旧的。

`new` 的结果带 Spotify 链接，用户想听就用 `play <链接>` 播放。发行查询有 12 小时缓存，且依赖 Spotify 搜索（每位歌手最多取 10 条），偶尔会漏掉个别发行、也不包含歌手只是客串（feat.）的歌，回答时不要说成「完整列表」。

## 聆听数据说明

- `stats` 读的是本地记录 `~/.config/spotify-control/history.db`。它由后台定时运行的 `log` 每 20 分钟从「最近播放」接口积累而来，所以**只覆盖开始记录之后的时间**；输出里有「记录从某天才开始」的提示时，要如实告诉用户。
- 分钟数是**估算**（按歌曲时长和前后播放间隔推算），会和 Spotify App 的「聆听统计资料」有出入；播放次数只算 30 秒以上的播放，和 Spotify 的规则一致。回答时说「约 xx 分钟」。
- `top` 是 Spotify 官方排行，只有名次没有次数，不要编造次数。
- 用户想要更早的历史：引导用户在 Spotify 网站「账户 → 隐私设置 → 下载你的数据」申请「扩展的串流历史记录」，收到后把文件放到服务器上运行 `import`。

`play`、`next`、`prev` 执行后会自动打印当前曲目，把结果用一两句话告诉用户即可（例如"已切到下一首：xxx — yyy"），不必贴原始输出。

用户说「我的歌单」「我收藏的」「我建的」时用 `--mine`（只在用户自己的歌单里找）；只说「放个 xxx 风格的歌单」时用 `--playlist`（全网搜索）。`--mine` 匹配到多个或找不到时，脚本会列出候选歌单，把候选告诉用户让用户选，不要自己乱猜。

"大声点/小声点"没有具体数值时，默认调整 10。用户一次说多件事（如"切下一首然后音量调到 30"）就按顺序执行多个命令。

## 首次设置

如果脚本提示缺少 `SPOTIFY_CLIENT_ID` 或"尚未授权"，说明还没配置，引导用户完成以下步骤（需要用户本人操作，不要替用户填写账号密码）：

1. 打开 https://developer.spotify.com/dashboard ，创建一个应用（勾选 Web API）。
2. 在应用设置里添加 Redirect URI：`http://127.0.0.1:8888/callback`。
3. 复制 Client ID，设置环境变量 `export SPOTIFY_CLIENT_ID=xxxx`
   （或写入 `~/.config/spotify-control/config.json`：`{"client_id": "xxxx"}`）。
4. 运行 `python3 scripts/spotify.py auth`，在弹出的浏览器里登录并同意授权。令牌保存在 `~/.config/spotify-control/token.json`，之后会自动刷新。

授权使用 PKCE，不需要 Client Secret。

**由 Claude 代为授权（推荐，用户只需在手机/电脑浏览器点同意）**：
1. 运行 `auth-url`，把打印出的链接发给用户，请用户打开并点「同意」。
2. 浏览器会跳到打不开的 `http://127.0.0.1:8888/callback?code=...`（正常现象），请用户把地址栏完整网址发回来。
3. 运行 `auth-finish '<用户发来的网址>'`（网址用单引号括起来）。

如果脚本提示「缺少这项权限，需要重新授权」，同样走这三步。

**用户自己在 VPS 终端授权**：回调地址仍然填 `http://127.0.0.1:8888/callback`（Spotify 只允许 http 用于 127.0.0.1，填 VPS 公网 IP 的 http 地址会被拒绝），授权时任选一种：
- `auth --manual`：在自己电脑的浏览器打开脚本打印的链接，同意后页面会跳到打不开的 `127.0.0.1:8888/callback?code=...`，把地址栏完整网址粘贴回终端即可。
- SSH 隧道：本地运行 `ssh -L 8888:127.0.0.1:8888 用户@VPS`，在这个 SSH 会话里运行 `auth`，本地浏览器打开链接，回调会经隧道送到 VPS。

`auth --manual` 需要交互输入，Claude 无法替用户完成，请让用户自己在终端里运行。

## 常见错误

- **没有活动的播放设备**：Spotify API 只能控制正在运行的客户端。让用户在手机/电脑上打开 Spotify（随便播一下），或用 `devices` 查看后 `transfer` 到某个设备。
- **需要 Premium**：Spotify 的播放控制接口只对 Premium 账号开放，免费账号只能用 `status` 和搜索。如实告诉用户。
- **令牌无效 (401)**：重新运行 `auth`。
- **搜不到**：换个关键词（加上歌手名、用原文歌名）再试一次，仍搜不到就问用户。
