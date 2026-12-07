#!/usr/bin/env python3
"""竖屏口语片段模板（黑底氛围光版）

版式（1080×1920）：
  · 背景：当前画面缩小、模糊、压暗做成氛围光，上下渐暗到黑
  · 顶部：灰色小标签（可不要）＋白色标题
  · 横屏画面：缩到 1080 宽，放在 y=486（比正中偏上 170px）
  · 字幕：放在画面底部，中文浅绿一行、英文白色一行，深色半透明底框
  · 重点词：画面下方左对齐，“重点词——”小标（可不要）＋浅绿英文＋音标＋浅灰中文；
    一次显示一组（1–2 个），说到时淡入上滑，下一组出现前淡出
  · 所有文字都在 y=1630 以上，避开小红书底部遮挡
层级：画面 > 字幕 > 重点词 > 标题

用法：
  python3 make_video.py 配置.json           # 检查＋出片＋导出 SRT
  python3 make_video.py 配置.json --check   # 只做检查和预览静帧，不出片
配置格式见 references/example-video-config.json 和 SKILL.md。
配置里的 source、output 可以写相对路径，相对的是配置文件所在的文件夹。
"""
import json
import os
import subprocess
import sys
import tempfile
from fractions import Fraction

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonts  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ---------- 版式常量 ----------
W, H, VID_H = 1080, 1920, 608
VID_Y = 486                          # 画面上沿（正中是 656，上移 170）
TAG_Y, TITLE_Y = 250, 340            # 小标签、标题的中心线
SUB_BOX_H = 104
SUB_Y = VID_Y + VID_H - 14 - SUB_BOX_H
WORDS_Y = VID_Y + VID_H + 52
SAFE_BOTTOM = 1630                   # 小红书底部遮挡线（约）
GREEN = (184, 246, 138)              # 字幕中文、重点词英文同色
ROW = 112

# ---------- 字体（查找规则见 fonts.py）----------
pf = fonts.cjk
IPA_F = fonts.ipa(28)
SUB_ZH, SUB_EN = pf(40), fonts.latin(29)
EN_F, ZH_F = fonts.latin(40, "bold"), pf(30, "regular")


# ---------- 工具 ----------
def probe_fps(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout.strip()
    r = r.split(",")[0].strip()
    return r, float(Fraction(r))


def check_duplicate_frames(path, start):
    """抽 10 秒看重复帧比例。约 20% 说明是 24 帧被硬转成 30 帧（会一顿一顿），应改用原片。"""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(start), "-t", "10", "-i", path, "-an",
                          "-vf", "scale=240:-1,mpdecimate,showinfo", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    kept = out.count("pts_time:")
    _, fps = probe_fps(path)
    ratio = 1 - kept / (fps * 10)
    return ratio


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_list(path, lines):
    """concat 列表：只写文件名（和列表放同一个文件夹），避免路径里的引号、反斜杠出问题。"""
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---------- 图层 ----------
def overlay_png(cfg, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = Image.new("L", (1, H))
    for y in range(H):
        dist = abs(y - (VID_Y + VID_H / 2)) / (H / 2)
        grad.putpixel((0, y), int(min(1, dist * 1.3) * 150))
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    shade.putalpha(grad.resize((W, H)))
    img.alpha_composite(shade)
    d = ImageDraw.Draw(img)
    if cfg.get("tag"):                # tag 留空就不画小标签
        d.text((W / 2, TAG_Y), cfg["tag"], font=pf(28, "medium"), fill=(150, 150, 150), anchor="mm")
    d.text((W / 2, TITLE_Y), cfg["title"], font=pf(62), fill=(240, 240, 240), anchor="mm")
    if d.textlength(cfg["title"], font=pf(62)) > W - 120:
        sys.exit("标题太长，放不下一行")
    img.save(path)


def sub_png(en, zh, path):
    img = Image.new("RGBA", (W, SUB_BOX_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    zw, ew = d.textlength(zh, font=SUB_ZH), d.textlength(en, font=SUB_EN)
    if max(zw, ew) > W - 120:
        return f"超一行：{zh} / {en}（{zw:.0f}/{ew:.0f}px，上限 {W - 120}）"
    bw = max(zw, ew) + 40
    x0 = (W - bw) / 2
    d.rounded_rectangle([x0, 0, x0 + bw, SUB_BOX_H], radius=8, fill=(0, 0, 0, 190))
    d.text((W / 2, 33), zh, font=SUB_ZH, fill=GREEN, anchor="mm")
    d.text((W / 2, 77), en, font=SUB_EN, fill="white", anchor="mm")
    img.save(path)


SHOW_WORDS_LABEL = True              # 配置里 "words_label": false 时不画“重点词——”小标


def words_png(entries, prog, path):
    img = Image.new("RGBA", (W, 52 + 2 * ROW + 40), (0, 0, 0, 0))
    if entries and prog != 0:
        e = 1 - (1 - abs(prog)) ** 3
        a = int(255 * e)
        dy = int((1 - e) * 24) if prog > 0 else 0
        d = ImageDraw.Draw(img)
        if SHOW_WORDS_LABEL:
            d.text((84, dy), "重点词", font=pf(24, "medium"), fill=(150, 150, 150, a), anchor="lt")
            d.line([170, dy + 14, 234, dy + 14], fill=(110, 110, 110, a), width=2)
        y = (52 if SHOW_WORDS_LABEL else 0) + dy
        for en, ipa, zh in entries:
            d.text((84, y), en, font=EN_F, fill=GREEN + (a,), anchor="lt")
            if ipa:
                d.text((84 + d.textlength(en, font=EN_F) + 18, y + 34), ipa, font=IPA_F, fill=(150, 150, 150, a), anchor="ls")
            d.text((84, y + 54), zh, font=ZH_F, fill=(205, 205, 205, a), anchor="lt")
            y += ROW
    img.save(path)


def build_subs(cfg, work, dur):
    lines, t, srt, errs = [], 0.0, [], []
    Image.new("RGBA", (W, SUB_BOX_H), (0, 0, 0, 0)).save(os.path.join(work, "sub_blank.png"))
    cues = cfg["cues"]
    for i, (s, e, en, zh) in enumerate(cues):
        s, e = s - cfg["start"], e - cfg["start"]
        nxt = cues[i + 1][0] - cfg["start"] if i + 1 < len(cues) else dur
        if e - s < 1.2:
            e = min(s + 1.2, nxt - 0.05)
        if 0 < nxt - e < 0.5:
            e = nxt
        zh = zh.rstrip("，。、")
        name = f"sub_{i + 1:03d}.png"
        err = sub_png(en, zh, os.path.join(work, name))
        if err:
            errs.append(f"第 {i + 1} 条字幕{err}")
            continue
        if s > t:
            lines += ["file 'sub_blank.png'", f"duration {s - t:.4f}"]
        lines += [f"file '{name}'", f"duration {e - s:.4f}"]
        t = e
        srt.append(f"{i + 1}\n{srt_time(s)} --> {srt_time(e)}\n{en}\n{zh}\n")
    lines += ["file 'sub_blank.png'", f"duration {max(dur - t, 0.01):.4f}", "file 'sub_blank.png'"]
    write_list(os.path.join(work, "subs.txt"), lines)
    return srt, errs


def build_words(cfg, work, dur, fps):
    lines, t, errs = [], 0.0, []
    words_png([], 0, os.path.join(work, "w_blank.png"))
    fr, A_IN, A_OUT, HOLD = 1 / fps, 8, 6, 8.0
    groups = cfg.get("words", [])
    for i, (t0, entries) in enumerate(groups):
        if len(entries) > 2:
            errs.append(f"第 {i + 1} 组重点词超过 2 个，会压到小红书遮挡区")
        for en, ipa, zh in entries:
            if ipa and not fonts.has_glyphs(IPA_F, ipa.replace(" ", "")):
                errs.append(f"第 {i + 1} 组重点词的音标 {ipa} 在本机字体里缺字，会显示成方块："
                            "装一个带音标的字体（如 DejaVu Sans）后重跑，或把这个词的音标留空")
        s = t0 - cfg["start"]
        nxt = groups[i + 1][0] - cfg["start"] if i + 1 < len(groups) else dur + 10
        e = min(s + HOLD, nxt - 0.1, dur - 0.05)
        if e - s < (A_IN + A_OUT) * fr + 0.5:
            errs.append(f"第 {i + 1} 组重点词显示不到 0.5 秒，和下一组离得太近")
            continue
        if s > t:
            lines += ["file 'w_blank.png'", f"duration {s - t:.4f}"]
        for k in range(1, A_IN + 1):
            name = f"w{i:02d}_in{k}.png"; words_png(entries, k / A_IN, os.path.join(work, name))
            lines += [f"file '{name}'", f"duration {fr:.6f}"]
        name = f"w{i:02d}_hold.png"; words_png(entries, 1, os.path.join(work, name))
        lines += [f"file '{name}'", f"duration {e - s - (A_IN + A_OUT) * fr:.4f}"]
        for k in range(A_OUT, 0, -1):
            name = f"w{i:02d}_out{k}.png"; words_png(entries, -(k - 0.5) / A_OUT, os.path.join(work, name))
            lines += [f"file '{name}'", f"duration {fr:.6f}"]
        t = e
    if dur > t:
        lines += ["file 'w_blank.png'", f"duration {dur - t:.4f}"]
    lines += ["file 'w_blank.png'"]
    write_list(os.path.join(work, "words.txt"), lines)
    return errs


def preview(cfg, work, out_png):
    """取第一组重点词出现后 1 秒的画面，合成一张预览静帧。"""
    groups = cfg.get("words", [])
    t = (groups[0][0] if groups else cfg["start"]) + 1.0
    f = os.path.join(work, "_frame.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", cfg["source"], "-frames:v", "1",
                    "-vf", f"scale={W}:{VID_H}", f], check=True)
    frame = Image.open(f).convert("RGBA")
    amb = frame.resize((135, 240)).resize((W, H), Image.BICUBIC).point(lambda v: int(v * 0.28))
    im = amb.convert("RGBA")
    im.alpha_composite(Image.open(os.path.join(work, "overlay.png")))
    im.alpha_composite(frame, (0, VID_Y))
    cue = next((c for c in cfg["cues"] if c[0] <= t <= c[1] + 0.5), None)
    if cue and not sub_png(cue[2], cue[3].rstrip("，。、"), os.path.join(work, "_s.png")):
        im.alpha_composite(Image.open(os.path.join(work, "_s.png")), (0, SUB_Y))
    words_png(groups[0][1] if groups else [], 1, os.path.join(work, "_w.png"))
    im.alpha_composite(Image.open(os.path.join(work, "_w.png")), (0, WORDS_Y))
    d = ImageDraw.Draw(im)
    d.line([0, SAFE_BOTTOM, W, SAFE_BOTTOM], fill=(226, 70, 60, 160), width=2)
    im.convert("RGB").save(out_png)


def load_config(path):
    """读配置；source、output 的相对路径按配置文件所在文件夹解析。"""
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    for k in ("source", "output"):
        cfg[k] = os.path.normpath(os.path.join(base, os.path.expanduser(cfg[k])))
    if not os.path.exists(cfg["source"]):
        sys.exit(f"找不到素材：{cfg['source']}")
    os.makedirs(os.path.dirname(cfg["output"]), exist_ok=True)
    return cfg


# ---------- 主流程 ----------
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    cfg = load_config(args[0])
    global SHOW_WORDS_LABEL
    SHOW_WORDS_LABEL = cfg.get("words_label", True)
    only_check = "--check" in sys.argv
    src, out = cfg["source"], cfg["output"]
    dur = cfg["end"] - cfg["start"]
    fps_str, fps = probe_fps(src)
    work = tempfile.mkdtemp(prefix="xhs_video_")

    print(f"素材：{os.path.basename(src)}  帧率 {fps_str}（{fps:.3f}）  片段 {dur:.1f} 秒")
    dup = check_duplicate_frames(src, cfg["start"])
    if abs(fps - 30) < 0.1 and 0.15 < dup < 0.25:
        print(f"⚠️ 素材 30 帧但有 {dup:.0%} 重复帧，像是 24 帧硬转来的，播放会一顿一顿；请改用原片（见 references/pitfalls.md）")

    overlay_png(cfg, os.path.join(work, "overlay.png"))
    srt, errs = build_subs(cfg, work, dur)
    errs += build_words(cfg, work, dur, fps)
    preview_png = os.path.splitext(out)[0] + "-预览.png"
    preview(cfg, work, preview_png)
    print("预览静帧：", preview_png)
    if errs:
        print("需要先改的地方："); [print("  ·", e) for e in errs]
        sys.exit(1)
    print("检查通过：字幕都是一行，重点词都在小红书遮挡线以上")
    if only_check:
        return

    fc = (f"[0:v]scale={W}:{VID_H}:flags=lanczos,setsar=1,split[v][a0];"
          f"[a0]scale=135:240,eq=saturation=1.1,gblur=sigma=6,scale={W}:{H}:flags=bicubic,"
          f"colorchannelmixer=rr=0.28:gg=0.28:bb=0.28,setsar=1,format=rgba[amb];"
          f"[1:v]format=rgba[ov];[amb][ov]overlay=0:0[b0];[b0][v]overlay=0:{VID_Y}[b1];"
          f"[2:v]fps={fps_str},format=rgba[s];[b1][s]overlay=0:{SUB_Y}:eof_action=pass[b2];"
          f"[3:v]fps={fps_str},format=rgba[w];[b2][w]overlay=0:{WORDS_Y}:eof_action=pass,"
          f"fade=t=in:st=0:d=0.3,fade=t=out:st={dur - 0.5:.3f}:d=0.5,format=yuv420p[vo];"
          f"[0:a]afade=t=in:st=0:d=0.2,afade=t=out:st={dur - 0.6:.3f}:d=0.6[a]")
    gop = round(fps * 2)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-stats",
           "-ss", f"{cfg['start']:.3f}", "-t", f"{dur:.3f}", "-i", src,
           "-loop", "1", "-framerate", fps_str, "-t", f"{dur:.3f}", "-i", os.path.join(work, "overlay.png"),
           "-f", "concat", "-safe", "0", "-i", os.path.join(work, "subs.txt"),
           "-f", "concat", "-safe", "0", "-i", os.path.join(work, "words.txt"),
           "-filter_complex", fc, "-map", "[vo]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-r", fps_str,
           "-profile:v", "high", "-level", "4.1", "-x264-params", f"ref=3:keyint={gop}:min-keyint={gop // 2}",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{dur:.3f}", out]
    subprocess.run(cmd, check=True)
    with open(os.path.splitext(out)[0] + ".srt", "w", encoding="utf-8") as f:
        f.write("\n".join(srt))
    print("完成：", out)


if __name__ == "__main__":
    main()
