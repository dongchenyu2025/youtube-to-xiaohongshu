#!/usr/bin/env python3
"""按间隔抽帧拼成总览图，用来挑封面截图和确认画面内容。
每格左上角是原片秒数；顶部的刻度线是画面宽度的 10%～90%，挑竖幅裁切位置用：
  封面 A / G 的竖幅裁切宽 = 画面高×3/4（1080p 是 810）；配置里的 cx = 刻度比例 × 画面宽（1080p 画面宽 1920）。
用法：python3 frames.py 素材.mp4 开始秒 结束秒 [间隔秒=3] [输出.jpg]
"""
import os, subprocess, sys, tempfile
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonts  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    src, a, b = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    step = float(sys.argv[4]) if len(sys.argv) > 4 else 3
    out = sys.argv[5] if len(sys.argv) > 5 else os.path.join(tempfile.gettempdir(), "xhs-frames.jpg")
    work = tempfile.mkdtemp(prefix="xhs_frames_")
    ts, t = [], a
    while t <= b:
        ts.append(round(t, 2)); t += step
    w, h, cols = 480, 270, 6
    rows = (len(ts) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), "white"); d = ImageDraw.Draw(sheet)
    f = fonts.latin(30)
    fs = fonts.latin(16)
    for i, t in enumerate(ts):
        p = os.path.join(work, f"{i}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", src, "-frames:v", "1", "-vf", f"scale={w}:{h}", p], check=True)
        x, y = i % cols * w, i // cols * h
        sheet.paste(Image.open(p), (x, y))
        for k in range(1, 10):
            d.line([x + k * w / 10, y, x + k * w / 10, y + 14], fill=(255, 60, 60), width=2)
            d.text((x + k * w / 10, y + 16), f"{k}", font=fs, fill=(255, 230, 0), anchor="mt", stroke_width=2, stroke_fill="black")
        d.text((x + 8, y + h - 8), f"{t:g}", font=f, fill="yellow", anchor="lb", stroke_width=3, stroke_fill="black")
    sheet.save(out, quality=85)
    print(out)

if __name__ == "__main__":
    main()
