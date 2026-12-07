# youtube-to-xiaohongshu

一个给 AI Agent 用的 Skill：发一条 YouTube 英语视频链接，Agent 帮你做出一套小红书竖屏跟读素材。

- **不需要任何 API Key**。选片段、审字幕、翻译、挑重点词、写文案，用的都是你自己那个 Agent（Codex、Claude Code、Gemini CLI……）本身的能力；下载、出片、出封面用的是你电脑上的 ffmpeg 和 Python。
- 走的是通用的 Agent Skills 格式（`SKILL.md` ＋ `scripts/`），支持这个格式的 Agent 都能装。

## 它交付什么

每个片段一个文件夹：

```
小红书/<片段名>/
├── <片段名>-竖屏9比16.mp4        1080×1920 成片：氛围光背景、画面内中英字幕、重点词带音标
├── <片段名>-竖屏9比16.srt        同名双语字幕
├── <片段名>-竖屏9比16-预览.png   版式预览（红线是小红书底部遮挡线）
├── 封面1～4.png                   4 张 1080×1440 封面：引号金句、无缝双拼 ×2、单图标题
├── 封面-总览.jpg
├── 标题文案.txt                   封面文案、5 个标题备选、正文、话题标签
├── <片段名>-配置.json             成片配置（以后改字幕、改重点词改它）
└── 封面-配置.json                 封面配置
```

## 流程

1. 下载 H.264 原片和 YouTube 自带字幕；
2. Agent 读完全片字幕，按视频时长给你 2–5 个 1–3 分钟的候选片段，每个用中英双语讲清主题——**这里会停下等你选**；
3. 你选定后，Agent 精审那一段的英文、翻译、挑 10–13 组重点词，剪出竖屏成片；
4. 出 4 张封面，写标题和正文文案；
5. 告诉你哪些地方需要你亲自听一下核对（Agent 听不到声音）。

## 安装

**最省事的办法**：把仓库链接发给你的 Agent，说“帮我安装这个 Skill”。

也可以手动装，任选其一：

```bash
# 通用（会问你装到哪个 Agent）
npx skills add dongchenyu2025/youtube-to-xiaohongshu
```

```bash
# Codex
git clone https://github.com/dongchenyu2025/youtube-to-xiaohongshu ~/.codex/skills/youtube-to-xiaohongshu
```

```bash
# Claude Code
git clone https://github.com/dongchenyu2025/youtube-to-xiaohongshu ~/.claude/skills/youtube-to-xiaohongshu
```

```bash
# Gemini CLI
gemini skills install https://github.com/dongchenyu2025/youtube-to-xiaohongshu
```

装完重开一个会话，Agent 就能看到这个 Skill。

## 电脑上需要有什么

| | 用途 | 安装 |
|---|---|---|
| Python 3.8+ | 跑脚本 | 系统自带或 python.org |
| ffmpeg（含 ffprobe） | 剪辑、截图 | macOS `brew install ffmpeg`；Windows `winget install Gyan.FFmpeg`；Linux `sudo apt install ffmpeg` |
| Pillow | 画字幕和封面 | `python3 -m pip install pillow` |
| yt-dlp | 下载 YouTube | macOS `brew install yt-dlp`；Windows `winget install yt-dlp.yt-dlp`；Linux `python3 -m pip install -U yt-dlp` |
| 本地 Whisper（兜底，平时不用装） | 视频没有 YouTube 字幕时转写 | 苹果芯片 Mac `python3 -m pip install mlx-whisper`；其他 `python3 -m pip install faster-whisper` |

不用自己记：让 Agent 跑一次 `scripts/check_env.py`，缺什么它会告诉你怎么装。

能访问 YouTube 的网络是前提。

## 怎么用

装好后直接对 Agent 说：

> 把这条视频做成小红书跟读素材：https://www.youtube.com/watch?v=……

或者给本地文件：

> 用这个视频和字幕做小红书竖屏跟读：/路径/视频.mp4 /路径/字幕.srt

常用的后续指令：“筛 3 个 90 秒以内的片段”“就要点单那一段”“封面 2 的字换成……”“重点词小标不要了”。

## 关于字幕质量

字幕的**文字**靠 Agent 自己的模型能力整理，**时间**靠 YouTube 字幕里的逐词时间，所以平时什么都不用额外装。脚本按下面的顺序取字幕：

1. **作者上传的 YouTube 字幕**：文字准；
2. **YouTube 自动字幕**：多半没有标点，会有错词，Agent 会给选中的片段补标点、重新断句、改错词；
3. **本机 Whisper（兜底）**：只有视频完全没有 YouTube 字幕时才用得上，需要自己装。

核对声音这一步，不同 Agent 能力不一样：能读音频文件的（如 Gemini CLI）会自己把选中的片段听一遍；读不了的（如 Codex）会按时间点列出拿不准的句子。不管哪种，**发布前请自己照着听一遍**。

## 下载时被 YouTube 要求“确认不是机器人”怎么办

这是 YouTube 对某些网络出口（代理、机房 IP）的限制，不是 Skill 坏了。脚本会停下，Agent 会按下面的顺序陪你处理，已经下好的文件不会重下：

1. 把 yt-dlp 升到最新版再试；
2. 你同意的话，让它读取浏览器里的 YouTube 登录信息（`--cookies chrome`，Windows 上建议用 Firefox）；
3. 用浏览器扩展把 youtube.com 的 cookies 导出成 `cookies.txt` 交给它（`--cookies-file`）；
4. 都不行：你自己用任何方式把视频下载好，把文件交给 Agent，它会按“本地视频”继续做。这时如果没有字幕文件，就需要装上面说的本地 Whisper。

## 字体

- 封面中文用仓库自带的思源黑体（Noto Sans SC，SIL OFL 1.1 许可，可商用，见 `fonts/OFL.txt`）。
- 成片里的中文：macOS 用系统苹方，其他系统用自带的思源黑体；英文和音标用各系统自带字体。
- 想让不同电脑出的片完全一样，运行前设环境变量 `XHS_FONTS=bundled`。

## 版权说明

这个 Skill 只是工具。下载和二次发布他人视频涉及的版权、授权和平台规则，由使用者自己负责。发布前请确认已获得授权或符合原作者的转载要求，并在笔记里注明出处。

## 目录

```
SKILL.md         给 Agent 看的流程说明
scripts/         9 个 Python 脚本（环境检查、下载、字幕、出片、封面……）
references/      版式规范、踩坑记录、封面规则、文案模板、配置样例
fonts/           思源黑体及其许可
```
