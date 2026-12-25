# VEX video relay（方案4）

用 GitHub Actions 的完整外网 + yt-dlp 下载 YouTube 视频，再把视频作为 artifact 交回本机。
专门给“本机 YouTube 被拦、但 GitHub 可访问”的环境使用。

## 手动触发（GitHub 网页）

1. 打开 Actions → `Fetch VEX videos` → Run workflow。
2. `urls` 填 YouTube 链接，一行一个。
3. `height` 默认 480，`max_items` 默认 1（频道/播放列表最多取几个）。
4. `sections` 可选，例如 `*00:00-00:30:00`，只取某个时间段（长直播切片用）。
5. 运行结束后在页面底部下载 artifact `vex-videos-<run_number>`。

## 本机触发

本机 E 盘有 `fetch\download_via_github.ps1` 和 `fetch\queue.txt`，双击 `下载队列.bat`
即可自动触发、等待、下载到 `E:\VEX竞赛视频\youtube\`。

## Cookies（如果 YouTube 提示 “Sign in to confirm you're not a bot”）

在仓库 Settings → Secrets and variables → Actions 新建 secret：

- Name: `YT_COOKIES_B64`
- Value: `cookies.txt`（Netscape 格式）的 base64 文本

工作流会自动使用它。没有配置时会依次尝试 `web_embedded` / `web_safari` / `ios` /
`tv` / `android_vr` 等 client。

## 注意

- artifact 存储按 GitHub 账号计费额度，通常 500MB 共享池；下载后请尽快删掉 artifact。
- 公开仓库的 GitHub-hosted runner 分钟数免费，但视频内容是公开的 VEX 比赛录像。
- 每个文件请控制在合理大小；长直播建议用 `sections` 分段下载。
