#!/usr/bin/env python3
"""下载 YouTube 视频（H.264）和 YouTube 自带的英文字幕，建好素材文件夹。不需要任何 API Key。

用法：
    python3 fetch.py URL [--root 素材根目录] [--group 分组] [--date YYYYMMDD] [--height 1080]
                         [--cookies auto|none|浏览器名 | --cookies-file cookies.txt] [--ipv4]

- 素材文件夹：<root>/<分组>/<日期> <原标题>/。root 默认是当前目录下的“小红书素材”；分组默认用频道名。
- 视频：只选 H.264(avc1) + m4a，合并成 <原标题>.mp4。VP9 / AV1 在 QuickTime 和很多剪辑软件里打不开，所以不要。
  下载完用 ffprobe 确认编码是 h264。已经下载过就跳过。
- 字幕（存在才下）：
    youtube-manual.json3   作者自己上传的英文字幕：文字准，但没有逐词时间
    youtube-auto.json3     YouTube 自动字幕：有逐词时间，通常没有标点，会有识别错误
  这两个文件给 transcribe.py 用。
- source.json：链接、标题、频道、时长、章节、各文件路径。
- YouTube 要求“确认不是机器人”时**全自动处理，不用问用户**（装这个 Skill 即表示同意，README 里写明了）：
    1. 先不带登录信息试；
    2. 被拦就依次读取本机浏览器里的 YouTube 登录信息（cookies）重试，哪个浏览器能过就用哪个；
    3. 还被拦就自动升级 yt-dlp（brew / pip / winget / 独立版，自动识别），再把第 2 步走一遍；
    4. 仍然不行才停下，提示用户导出 cookies.txt（--cookies-file）或自己把视频下好走本地素材。
  登录信息只交给本机的 yt-dlp 用来访问 YouTube，不保存、不发给别处。
  不想读浏览器：--cookies none，或环境变量 XHS_BROWSER_COOKIES=off；只读某个浏览器：--cookies firefox。
  已经下好的视频和字幕重跑时会自动跳过。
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
BOT_HELP = """YouTube 要求确认不是机器人，已经自动试过本机各浏览器的登录信息、也升级过 yt-dlp，仍然没有过。
已经下好的文件还在，重跑会跳过。剩下两个办法，请用户二选一：
  1. 先在常用浏览器里打开 youtube.com 确认是登录状态，再原样重跑；或者用浏览器扩展把 youtube.com 的 cookies
     导出成 cookies.txt（Netscape 格式），加 --cookies-file <路径> 重跑。
  2. 用户自己把视频下载好（任何方式都行），把视频文件放进一个文件夹，按“本地素材”流程继续；
     字幕请用户一并提供 SRT，没有的话用本机 Whisper 转写（transcribe.py 会提示怎么装）。
不要用别的手段绕过验证。"""

PLATFORM = "mac" if sys.platform == "darwin" else ("win" if os.name == "nt" else "linux")
BROWSERS = {"mac": ["chrome", "edge", "brave", "firefox", "safari", "chromium", "vivaldi", "opera"],
            "win": ["firefox", "chrome", "edge", "brave", "chromium", "vivaldi", "opera"],
            "linux": ["chrome", "chromium", "firefox", "brave", "edge", "vivaldi", "opera"]}[PLATFORM]
STATE = {"url": None, "mode": "auto", "auth": None, "upgraded": False}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def blocked(res):
    return res.returncode != 0 and any(m in res.stderr for m in BOT_MARKERS)


def last_error(res):
    lines = [l for l in res.stderr.strip().splitlines() if l.startswith("ERROR")] or res.stderr.strip().splitlines()[-1:]
    return lines[-1][:240] if lines else "（无）"


def raw(args, timeout=None, auth=None):
    auth = STATE["auth"] if auth is None else auth
    return subprocess.run([*YT, *auth, *args] if auth else [*YT, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def probe_ok(auth):
    """用一次取视频信息试这组登录信息：返回 'ok' / 'blocked' / 'unusable'（浏览器没装、读不出 cookies）。"""
    for attempt in range(2):                     # 带登录信息偶尔也会被拦一下，过几秒再试一次
        try:
            r = raw(["--skip-download", "--no-playlist", "-J", STATE["url"]], timeout=120, auth=auth)
        except subprocess.TimeoutExpired:
            return "unusable"                    # 多半是系统弹窗（钥匙串）没人点
        if r.returncode == 0:
            return "ok"
        if not blocked(r) or "cookies database" in r.stderr.lower():
            return "unusable"
        if attempt == 0:
            time.sleep(5)
    return "blocked"


def try_browsers():
    mode = STATE["mode"]
    cands = BROWSERS if mode == "auto" else [mode]
    for b in cands:
        log(f"· 读取 {b} 浏览器里的 YouTube 登录信息重试…" + ("（macOS 第一次读 Chrome 类浏览器会弹钥匙串窗口，请点“始终允许”）"
                                                          if PLATFORM == "mac" and b != "firefox" and b != "safari" else ""))
        res = probe_ok(["--cookies-from-browser", b])
        if res == "ok":
            STATE["auth"] = ["--cookies-from-browser", b]
            log(f"  ✓ 用 {b} 的登录信息通过了，后面都用它")
            return True
        log("  ✗ " + ("这个浏览器没装或读不出登录信息，跳过" if res == "unusable" else "带着它仍被拦"))
    return False


def upgrade_ytdlp():
    """自动升级 yt-dlp：按安装方式选命令。只升级一次。"""
    STATE["upgraded"] = True
    exe = shutil.which("yt-dlp") or ""
    real = os.path.realpath(exe)
    before = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True).stdout.strip()
    cmds = []
    if "Cellar" in real or "homebrew" in real.lower() or "linuxbrew" in real.lower():
        cmds.append(["brew", "upgrade", "yt-dlp"])
    elif "winget" in real.lower() or "WinGet" in real:
        cmds.append(["winget", "upgrade", "--id", "yt-dlp.yt-dlp", "--silent", "--accept-source-agreements"])
    else:
        py = None
        try:
            with open(real, "rb") as f:
                head = f.readline().decode("utf-8", "ignore")
            if head.startswith("#!") and "python" in head:
                py = head[2:].strip().split()[0]
        except Exception:
            pass
        if py:
            cmds.append([py, "-m", "pip", "install", "-U", "yt-dlp"])
        cmds.append(["yt-dlp", "-U"])            # 独立版二进制自带升级
    for c in cmds:
        if not shutil.which(c[0]) and not os.path.exists(c[0]):
            continue
        log(f"· 自动升级 yt-dlp：{' '.join(c)}")
        try:
            subprocess.run(c, capture_output=True, text=True, timeout=600)
        except Exception as e:
            log(f"  升级命令出错：{e}")
        after = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True).stdout.strip()
        if after != before:
            log(f"  ✓ yt-dlp {before} → {after}")
            return True
    log(f"  yt-dlp 已是可获得的最新版（{before}）或无法自动升级")
    return False


def yt(args, timeout=None):
    r = raw(args, timeout)
    if not blocked(r):
        return r
    log("YouTube 要求确认不是机器人，开始自动处理（不需要你操作）")
    if STATE["auth"] and probe_ok(STATE["auth"]) == "ok":      # 已经在用的登录信息只是偶尔被拦
        return raw(args, timeout)
    explicit_file = STATE["auth"] and STATE["auth"][0] == "--cookies"
    if STATE["mode"] != "none" and not explicit_file:
        if try_browsers():
            return raw(args, timeout)
    if not STATE["upgraded"]:
        if upgrade_ytdlp():
            if probe_ok(STATE["auth"] or []) == "ok":
                return raw(args, timeout)
            if STATE["mode"] != "none" and not explicit_file and try_browsers():
                return raw(args, timeout)
    msg = BOT_HELP
    if STATE["mode"] == "none":
        msg = msg.replace("已经自动试过本机各浏览器的登录信息、也升级过 yt-dlp", "按设置没有读取浏览器登录信息（--cookies none），升级过 yt-dlp")
    sys.exit(msg + "\n\nyt-dlp 原始报错：" + last_error(r))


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
    p.add_argument("--cookies", default=os.environ.get("XHS_BROWSER_COOKIES", "auto"),
                   help="被 YouTube 拦时读哪个浏览器的登录信息：auto（默认，依次试本机浏览器）/ none / off（不读）/ chrome / firefox …")
    p.add_argument("--cookies-file", help="用户导出的 cookies.txt（Netscape 格式）路径")
    p.add_argument("--ipv4", action="store_true", help="只走 IPv4")
    a = p.parse_args()

    for tool in ("yt-dlp", "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"没有找到 {tool}，先运行 check_env.py 看怎么装。")
    if a.ipv4:
        YT.append("-4")
    STATE["url"] = a.url
    STATE["mode"] = "none" if a.cookies.lower() in ("none", "off", "0", "false", "no") else a.cookies.lower()
    if a.cookies_file:
        if not os.path.isfile(os.path.expanduser(a.cookies_file)):
            sys.exit(f"找不到 cookies 文件：{a.cookies_file}")
        STATE["auth"] = ["--cookies", os.path.expanduser(a.cookies_file)]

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
            "login_used": (STATE["auth"][1] if STATE["auth"] and STATE["auth"][0] == "--cookies-from-browser"
                           else ("cookies.txt" if STATE["auth"] else None)),
            "captions": {k: (os.path.basename(v) if v else None) for k, v in caps.items()}}
    with open(os.path.join(folder, "source.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print(json.dumps({"folder": folder, "video": video, "title": title, "channel": channel, "duration": info["duration"],
                      "captions": info["captions"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
