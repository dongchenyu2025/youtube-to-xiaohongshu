#!/usr/bin/env python3
"""检查本机能不能跑这个 skill，缺什么就给出安装命令。第一次用、或者某一步报“找不到命令”时运行。

    python3 check_env.py

必需：Python 3.8+、ffmpeg（带 libx264 和 aac）、ffprobe、Pillow；从 YouTube 链接开始做还需要 yt-dlp。
可选：numpy（只有 align_offset.py 用）、本地 Whisper（mlx-whisper 或 faster-whisper；兜底用，
      只有视频没有 YouTube 字幕、或用户明确嫌字幕不准时才需要）。
缺必需项时退出码是 1。安装任何东西之前先告诉用户要装什么、得到同意再装。
"""
import os
import platform
import shutil
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OS = {"Darwin": "mac", "Windows": "win"}.get(platform.system(), "linux")
HINT = {
    "ffmpeg": {"mac": "brew install ffmpeg", "win": "winget install Gyan.FFmpeg",
               "linux": "sudo apt install ffmpeg（或发行版自己的包管理器）"},
    "yt-dlp": {"mac": "brew install yt-dlp", "win": "winget install yt-dlp.yt-dlp",
               "linux": "python3 -m pip install -U yt-dlp"},
}
missing, optional = [], []


def ok(name, detail=""):
    print(f"  ✓ {name}  {detail}")


def bad(name, how, required=True):
    (missing if required else optional).append(name)
    print(f"  ✗ {name}  →  {how}" if required else f"  – {name}（可选）  →  {how}")


def version(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        return (r.stdout or r.stderr).strip().splitlines()[0][:70]
    except Exception:
        return ""


def main():
    print(f"系统：{platform.system()} {platform.machine()}，Python {platform.python_version()}")
    print("必需：")
    if sys.version_info >= (3, 8):
        ok("Python 3.8+")
    else:
        bad("Python 3.8+", "升级 Python")

    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool):
            ok(tool, version([tool, "-version"]))
        else:
            bad(tool, HINT["ffmpeg"][OS])
    if shutil.which("ffmpeg"):
        enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        for e in ("libx264", "aac"):
            if f" {e} " in enc:
                ok(f"ffmpeg 编码器 {e}")
            else:
                bad(f"ffmpeg 编码器 {e}", "换一个完整版 ffmpeg：" + HINT["ffmpeg"][OS])

    try:
        import PIL
        ok("Pillow", PIL.__version__)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import fonts
        print("字体：")
        for k, v in fonts.describe().items():
            print(f"  · {k}：{v}")
    except ImportError:
        bad("Pillow", "python3 -m pip install pillow")

    print("从 YouTube 链接开始做时需要：")
    if shutil.which("yt-dlp"):
        ok("yt-dlp", version(["yt-dlp", "--version"]) + "（下载失败时先升级到最新版）")
    else:
        bad("yt-dlp", HINT["yt-dlp"][OS])

    print("可选：")
    try:
        import numpy
        ok("numpy", numpy.__version__)
    except ImportError:
        bad("numpy", "python3 -m pip install numpy（只有 align_offset.py 用）", required=False)
    engines = []
    for mod in ("mlx_whisper", "faster_whisper"):
        try:
            __import__(mod)
            engines.append(mod)
        except Exception:
            pass
    if engines:
        ok("本地 Whisper", "、".join(engines) + "（兜底用）")
    else:
        apple = OS == "mac" and platform.machine() == "arm64"
        bad("本地 Whisper", "平时用不到，不用装。只有视频没有 YouTube 字幕时才需要："
            + ("python3 -m pip install mlx-whisper" if apple else "python3 -m pip install faster-whisper")
            + "（第一次用会下载模型）", required=False)

    print()
    if missing:
        print("缺少必需项：" + "、".join(missing) + "。把上面的安装命令告诉用户，得到同意后再装。")
        sys.exit(1)
    print("必需项齐全，可以开工。" + ("（可选项没装不影响出片）" if optional else ""))


if __name__ == "__main__":
    main()
