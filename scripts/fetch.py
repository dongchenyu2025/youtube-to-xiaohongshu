#!/usr/bin/env python3
"""下载 YouTube 视频（H.264）和 YouTube 自带的英文字幕，建好素材文件夹。不需要任何 API Key。

用法：
    python3 fetch.py URL [--root 素材根目录] [--group 分组] [--date YYYYMMDD] [--height 1080]
                         [--cookies 浏览器 | --cookies-file cookies.txt] [--ipv4]

- 素材文件夹：<root>/<分组>/<日期> <原标题>/。root 默认是当前目录下的“小红书素材”；分组默认用频道名。
- 视频：只选 H.264(avc1) + m4a，合并成 <原标题>.mp4。VP9 / AV1 在 QuickTime 和很多剪辑软件里打不开，所以不要。
  下载完用 ffprobe 确认编码是 h264。已经下载过就跳过。
- 字幕（存在才下）：
    youtube-manual.json3   作者自己上传的英文字幕：文字准，但没有逐词时间
    youtube-auto.json3     YouTube 自动字幕：有逐词时间，通常没有标点，会有识别错误
  这两个文件给 transcribe.py 用。
- source.json：链接、标题、频道、时长、章节、各文件路径。
- YouTube 要求“确认不是机器人”时脚本会停下，并按顺序列出兜底办法（升级 yt-dlp → 用浏览器登录信息 →
  用导出的 cookies.txt → 用户自己把视频放进来走本地素材）。**读取登录信息前先问用户同不同意**，不要自己默认加，
  也不要用别的手段绕过验证。已经下好的视频和字幕重跑时会自动跳过。
- 网络不通 IPv6、每次请求都要等很久时加 `--ipv4`。
最后一行打印 JSON：{"folder":..., "video":..., "title":..., "channel":..., "duration":...}
"""
import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BOT_MARKERS = ("confirm you're not a bot", "confirm you’re not a bot", "Sign in to confirm", "cookies-from-browser")
YT = ["yt-dlp", "--socket-timeout", "15", "--retries", "3", "--extractor-retries", "2"]
BOT_HELP = """YouTube 要求确认不是机器人，这一步没有完成（已经下好的文件还在，重跑会跳过）。
这通常是当前网络的出口 IP（代理、机房 IP）被 YouTube 要求登录后才能看。按顺序试，前一个不行再试下一个：
  1. 把 yt-dlp 升到最新版再重跑（旧版本经常被拦）：yt-dlp -U，或 python3 -m pip install -U yt-dlp，或 brew upgrade yt-dlp
  2. 问用户同不同意读取浏览器里的 YouTube 登录信息；同意后加 --cookies chrome（或 firefox / edge / safari，
     用户平时登录 YouTube 的那个）重跑。Windows 上读 Chrome、Edge 经常失败，改用 firefox，或者用第 3 条。
  3. 请用户用浏览器扩展把 youtube.com 的 cookies 导出成 cookies.txt（Netscape 格式），加 --cookies-file <路径> 重跑。
  4. 都不行：请用户自己把视频下载好（任何方式都行），把视频文件放进一个文件夹，按“本地素材”流程继续；
     字幕请用户一并提供 SRT，没有的话用本机 Whisper 转写（transcribe.py 会提示怎么装）。
不要用别的手段绕过验证。"""


def yt(args, timeout=None):
    def run():
        return subprocess.run([*YT, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)

    def blocked(res):
        return res.returncode != 0 and any(m in res.stderr for m in BOT_MARKERS)

    r = run()
    signed_in = "--cookies-from-browser" in YT or "--cookies" in YT
    for wait in (5, 15):             # 带了登录信息偶尔也会被拦一下，过几秒重试通常就好
        if not (signed_in and blocked(r)):
            break
        print(f"带着登录信息仍被要求验证，{wait} 秒后重试…", file=sys.stderr)
        time.sleep(wait)
        r = run()
    if blocked(r):
        last = [l for l in r.stderr.strip().splitlines() if l.startswith("ERROR")] or r.stderr.strip().splitlines()[-1:]
        sys.exit(BOT_HELP + "\n\nyt-dlp 原始报错：" + (last[-1][:300] if last else "（无）")
                 + ("\n（这次已经带了登录信息、重试 2 次仍被拦：先原样重跑一次；还不行就确认那个浏览器里的 YouTube 是登录状态，或换第 3 条）"
                    if signed_in else ""))
    return r


def safe(name):
    return re.sub(r'[/:\\*?"<>|]', "-", name).strip().rstrip(".")


def probe(path, entries, stream="v:0"):
    r = subprocess.run(["ffprobe", "-v", "error", *(["-select_streams", stream] if stream else []),
                        "-show_entries", entries, "-of", "csv=p=0", path], capture_output=True, text=True)
    return r.stdout.strip().split(",")[0].strip()


def pick_langs(meta):
    """挑字幕语言代码：作者上传的英文字幕、YouTube 自动英文字幕（优先原始识别结果 en-orig，不要机器翻译出来的）。"""
    manual = [k for k in (meta.get("subtitles") or {}) if k.lower().startswith("en")]
    manual.sort(key=lambda k: (k.lower() != "en", k))
    auto_all = meta.get("automatic_captions") or {}
    auto = "en-orig" if "en-orig" in auto_all else ("en" if "en" in auto_all else None)
    return (manual[0] if manual else None), auto


def fetch_caption(url, lang, auto, dest):
    """下载一条字幕（json3 格式）到 dest；失败只提示，不影响视频。"""
    tmp = tempfile.mkdtemp(prefix="xhs_subs_")
    flags = ["--write-auto-subs"] if auto else ["--write-subs", "--no-write-auto-subs"]
    try:
        r = yt(["-q", "--no-progress", "--skip-download", *flags, "--sub-langs", lang, "--sub-format", "json3",
                "--sleep-subtitles", "2", "-o", os.path.join(tmp, "cap.%(ext)s"), url], timeout=240)
    except subprocess.TimeoutExpired:
        print(f"⚠ 字幕下载超时（{lang}），跳过；可以稍后重跑本命令补下")
        return None
    hits = glob.glob(os.path.join(tmp, "*.json3"))
    if r.returncode != 0 or not hits:
        print(f"⚠ 字幕下载失败（{lang}）：{r.stderr.strip()[-200:]}")
        return None
    shutil.move(hits[0], dest)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url")
    p.add_argument("--root", default="小红书素材", help="素材根目录，默认是当前目录下的“小红书素材”")
    p.add_argument("--group", help="一级分组，默认用频道名")
    p.add_argument("--date", default=datetime.date.today().strftime("%Y%m%d"))
    p.add_argument("--height", type=int, default=1080, help="最高分辨率（高），默认 1080")
    p.add_argument("--cookies", help="从哪个浏览器读 YouTube 登录信息（chrome / firefox / edge / safari）；要先征得用户同意")
    p.add_argument("--cookies-file", help="用户导出的 cookies.txt（Netscape 格式）路径")
    p.add_argument("--ipv4", action="store_true", help="只走 IPv4")
    a = p.parse_args()

    for tool in ("yt-dlp", "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"没有找到 {tool}，先运行 check_env.py 看怎么装。")
    if a.ipv4:
        YT.append("-4")
    if a.cookies_file:
        if not os.path.isfile(os.path.expanduser(a.cookies_file)):
            sys.exit(f"找不到 cookies 文件：{a.cookies_file}")
        YT.extend(["--cookies", os.path.expanduser(a.cookies_file)])
    elif a.cookies:
        YT.extend(["--cookies-from-browser", a.cookies])

    r = yt(["--skip-download", "--no-playlist", "-J", a.url])
    if r.returncode != 0:
        sys.exit(f"取视频信息失败（多半是网络；连不上 YouTube 时先确认代理）：\n{r.stderr[-1200:]}")
    meta = json.loads(r.stdout)
    title, channel, vid = meta["title"], meta.get("channel") or meta.get("uploader") or "未知频道", meta["id"]
    base = safe(title)
    folder = os.path.abspath(os.path.join(os.path.expanduser(a.root), safe(a.group or channel), f"{a.date} {base}"))
    os.makedirs(folder, exist_ok=True)
    video = os.path.join(folder, f"{base}.mp4")

    if os.path.exists(video) and probe(video, "stream=codec_name") == "h264":
        print("视频已经下载过，跳过：", video)
    else:
        h = a.height
        fmt = f"bv*[vcodec^=avc1][height<={h}]+ba[ext=m4a]/b[vcodec^=avc1][height<={h}]/b[vcodec^=avc1]"
        r = yt(["-q", "--no-progress", "--no-playlist", "-f", fmt, "--merge-output-format", "mp4", "-o", video, a.url])
        if r.returncode != 0:
            sys.exit(f"视频下载失败（网络断续时直接重跑即可）：\n{r.stderr[-1200:]}")
    codec = probe(video, "stream=codec_name")
    if codec != "h264":
        sys.exit(f"下载到的编码是 {codec}，不是 h264。先把 yt-dlp 升到最新（yt-dlp -U 或 pip install -U yt-dlp）再试。")

    manual_lang, auto_lang = pick_langs(meta)
    caps = {"manual": None, "auto": None}
    for kind, lang in (("manual", manual_lang), ("auto", auto_lang)):
        dest = os.path.join(folder, f"youtube-{kind}.json3")
        if os.path.exists(dest):
            caps[kind] = dest
        elif lang:
            caps[kind] = fetch_caption(a.url, lang, kind == "auto", dest)
    if not caps["manual"] and not caps["auto"]:
        print("⚠ 这条视频没有可用的 YouTube 英文字幕，需要本地转写（见 transcribe.py）")

    duration = float(probe(video, "format=duration", stream=None) or meta.get("duration") or 0)
    info = {"url": meta.get("webpage_url") or a.url, "video_id": vid, "title": title, "channel": channel,
            "duration": round(duration, 2), "fps": probe(video, "stream=r_frame_rate"), "codec": codec,
            "height": int(probe(video, "stream=height") or 0),
            "chapters": [{"start": c.get("start_time"), "end": c.get("end_time"), "title": c.get("title")}
                         for c in (meta.get("chapters") or [])],
            "video": os.path.basename(video),
            "captions": {k: (os.path.basename(v) if v else None) for k, v in caps.items()}}
    with open(os.path.join(folder, "source.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print(json.dumps({"folder": folder, "video": video, "title": title, "channel": channel, "duration": info["duration"],
                      "captions": info["captions"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
