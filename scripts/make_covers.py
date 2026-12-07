#!/usr/bin/env python3
"""小红书封面（1080×1440）：每个片段默认 4 张 = A 引号金句 + E 无缝双拼 ×2 + G 单图顶部两行标题。
规则见 references/cover-guide.md；配置样例 references/example-cover-config.json
用法：python3 make_covers.py 封面-配置.json   → 在 out_dir 出各张封面和 封面-总览.jpg
样式：A 引号金句 / B 双语字幕 / C 三行心声 / E 无缝双拼 / F 单图顶部标题（压暗版） / G 阳光单图顶部标题
配置里的 source、out_dir 可以写相对路径，相对的是配置文件所在的文件夹。
"""
import json
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageStat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonts  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

W, H = 1080, 1440
RED, YELLOW, GREEN, WHITE, INK = (232, 52, 44), (255, 214, 64), (150, 240, 120), (255, 255, 255), (20, 20, 22)
noto = fonts.noto


def grab(src, t, work):
    p = os.path.join(work, f"{t}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", src, "-frames:v", "1", p], check=True)
    return Image.open(p).convert("RGB")


def portrait(frame, cx):
    """横屏帧裁 3:4 竖幅，cx 是人物中心的 x 像素。"""
    fw, fh = frame.size; cw = round(fh * 3 / 4)
    x0 = min(max(cx - cw // 2, 0), fw - cw)
    im = frame.crop((x0, 0, x0 + cw, fh)).resize((W, H), Image.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    return im.convert("RGBA")


def land(frame, w, h, focus=(0.5, 0.5)):
    fw, fh = frame.size; r = w / h
    cw, ch = (fh * r, fh) if fw / fh > r else (fw, fw / r)
    x = min(max(focus[0] * fw - cw / 2, 0), fw - cw); y = min(max(focus[1] * fh - ch / 2, 0), fh - ch)
    im = frame.crop((int(x), int(y), int(x + cw), int(y + ch))).resize((w, h), Image.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(radius=2, percent=50, threshold=2)).convert("RGBA")


def shade(im, y0, y1, a0, a1):
    o = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(o)
    for y in range(y0, y1):
        t = (y - y0) / max(1, y1 - y0); d.line([(0, y), (W, y)], fill=(0, 0, 0, int(a0 + (a1 - a0) * t ** 1.3)))
    im.alpha_composite(o)


def text(im, xy, s, font, fill, anchor="mm", shadow=True, stroke=0):
    if shadow:
        m = Image.new("L", im.size, 0); ImageDraw.Draw(m).text(xy, s, font=font, fill=255, anchor=anchor, stroke_width=stroke)
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); sh.putalpha(m.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * .7)))
        im.alpha_composite(sh, (0, 5))
    ImageDraw.Draw(im).text(xy, s, font=font, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=INK)


def fit(make, size, s, maxw):
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    while d.textlength(s, font=make(size)) > maxw and size > 30: size -= 2
    return make(size)


def label(im, cx, cy, s, font, bg, fg, padx=26, h=None, radius=6):
    d = ImageDraw.Draw(im); tw = d.textlength(s, font=font); h = h or font.size + 30
    d.rounded_rectangle([cx - tw / 2 - padx, cy - h / 2, cx + tw / 2 + padx, cy + h / 2], radius=radius, fill=bg)
    d.text((cx, cy), s, font=font, fill=fg, anchor="mm")


BROWN, DBROWN = (92, 52, 20), (60, 34, 14)

TEXT_MODE = "shadow"       # 默认：白字柔和投影。每张封面配置里 "text_mode" 可覆盖：stroke / shadow / color / block


def pop_text(im, xy, s, font, fill=WHITE, anchor="mm"):
    """按字底下的背景明暗配字（字要和背景呼应，核心是突出字；不一定要描边）。
    stroke 描边：亮底白字粗棕描边，暗底细描边；
    shadow 不描边：白字＋双层暖棕柔和投影；
    color  不描边：亮底用深棕字，暗底用暖黄字，各配一层轻投影；
    block  不描边：字下垫一块半透明奶白色块，深棕字。"""
    d = ImageDraw.Draw(im); box = d.textbbox(xy, s, font=font, anchor=anchor)
    box = [max(0, int(box[0])), max(0, int(box[1])), min(W, int(box[2])), min(H, int(box[3]))]
    lum = ImageStat.Stat(im.convert("L").crop(box)).mean[0]

    def soft(col, a, blur, sw=0, dy=5):
        m = Image.new("L", im.size, 0); ImageDraw.Draw(m).text(xy, s, font=font, fill=255, anchor=anchor, stroke_width=sw)
        sh = Image.new("RGBA", im.size, col + (0,)); sh.putalpha(m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(min(255, v * a))))
        im.alpha_composite(sh, (0, dy))

    if TEXT_MODE == "shadow":
        soft((80, 44, 12), .95, 6, sw=2, dy=4); soft((80, 44, 12), .6, 22, dy=8)
        ImageDraw.Draw(im).text(xy, s, font=font, fill=fill, anchor=anchor)
    elif TEXT_MODE == "color":
        if lum > 105:
            soft((255, 248, 232), .9, 16, sw=4, dy=0)
            ImageDraw.Draw(im).text(xy, s, font=font, fill=DBROWN, anchor=anchor)
        else:
            soft((60, 30, 8), .7, 14, dy=5)
            ImageDraw.Draw(im).text(xy, s, font=font, fill=(255, 224, 110), anchor=anchor)
    elif TEXT_MODE == "block":
        pad = 22; o = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(o).rounded_rectangle([box[0] - pad, box[1] - pad + 4, box[2] + pad, box[3] + pad - 2], radius=14, fill=(255, 249, 236, 225))
        im.alpha_composite(o)
        ImageDraw.Draw(im).text(xy, s, font=font, fill=DBROWN, anchor=anchor)
    else:
        sw, sc, sa = (6, BROWN, .45) if lum > 150 else ((5, BROWN, .5) if lum > 90 else (3, DBROWN, .6))
        soft((90, 50, 15), sa, 14, sw=sw, dy=6)
        ImageDraw.Draw(im).text(xy, s, font=font, fill=fill, anchor=anchor, stroke_width=sw, stroke_fill=sc)
    return lum


# ---- A 引号金句 + 红色标签 + 署名
def style_a(frame, c):
    im = portrait(frame, c["cx"])
    sunny_mode = c.get("grade") == "sunny"
    if sunny_mode:
        im = sunny(im, c)
    else:
        shade(im, 640, H, 0, 175)
    y = c.get("y", 860); wt = c.get("weight", 900)
    for line in c["quote"]:
        f = fit(lambda s: noto(wt, s), 124, line, 1000)
        pop_text(im, (W / 2, y), line, f) if sunny_mode else text(im, (W / 2, y), line, f, WHITE)
        y += 146
    label(im, W / 2 + 120, y + 24, c["tag"], noto(900, 64), tuple(c.get("tag_bg", RED)), WHITE, padx=30, h=100, radius=10)
    d = ImageDraw.Draw(im); f = noto(800, 38); s = c["by"]; tw = d.textlength(s, font=f)
    x = W / 2 - tw / 2 + 50; d.line([x - 110, y + 160, x - 24, y + 160], fill=WHITE, width=4)
    pop_text(im, (x, y + 160), s, f, anchor="lm") if sunny_mode else text(im, (x, y + 160), s, f, WHITE, anchor="lm")
    return im


# ---- B 双语字幕金句
def style_b(frame, c):
    im = portrait(frame, c["cx"]); shade(im, 900, H, 0, 120)
    y = c.get("y", 1150)
    text(im, (W / 2, y), c["zh"], fit(lambda s: noto(900, s), 130, c["zh"], 1000), GREEN, stroke=7)
    text(im, (W / 2, y + 125), c["en"], fit(fonts.serif_bold_italic, 50, c["en"], 980), WHITE, stroke=3)
    if c.get("corner"):
        label(im, 40 + ImageDraw.Draw(im).textlength(c["corner"], font=noto(700, 34)) / 2 + 22, 76, c["corner"], noto(700, 34), (0, 0, 0, 150), WHITE, padx=22, h=62, radius=31)
    return im


# ---- C 小标签 + 署名 + 三行心声大字
def style_c(frame, c):
    im = portrait(frame, c["cx"]); shade(im, 520, H, 0, 215)
    d = ImageDraw.Draw(im); x = 72; y = c.get("y", 760)
    d.text((x, y), c["kicker"], font=noto(900, 44), fill=YELLOW, anchor="lm")
    d.line([x, y + 44, x + 60, y + 44], fill=WHITE, width=3)
    if c.get("by"):
        text(im, (x, y + 92), c["by"], noto(700, 36), WHITE, anchor="lm")
    y += 210 if c.get("by") else 150
    for s, hl in c["lines"]:
        f = fit(lambda z: noto(900, z), c.get("size", 140), s, W - 2 * x)
        text(im, (x, y), s, f, RED if hl == "red" else (YELLOW if hl else WHITE), anchor="lm"); y += c.get("step", 162)
    return im


# ---- F 单图意境＋顶部两行标题＋黄色小标（顶部压暗，适合播客访谈、严肃内容）
def style_f(frame, c):
    im = portrait(frame, c["cx"]); im = ImageEnhance.Brightness(im).enhance(0.94)
    shade(im, 0, 640, 190, 0)
    mk = lambda z: noto(900, z)
    y = c.get("y", 175); size = c.get("size", 108); step = c.get("step", 132)
    for i, line in enumerate(c["lines"]):
        col = YELLOW if c.get("hl") == i else WHITE
        text(im, (W / 2, y), line, fit(mk, size, line, 960), col); y += step
    if c.get("sub"):
        f = noto(700, 42); d = ImageDraw.Draw(im); tw = d.textlength(c["sub"], font=f); sy = y + 4
        d.rectangle([W / 2 - tw / 2 - 22, sy - 32, W / 2 + tw / 2 + 22, sy + 32], fill=YELLOW)
        d.text((W / 2, sy), c["sub"], font=f, fill=INK, anchor="mm")
    return im


# ---- 阳光调色：不加黑色渐变，画面调暖调亮（黑色深蓝像播客访谈，vlog 要阳光正能量）
def sunny(im, c):
    im = im.convert("RGB")
    im = ImageEnhance.Brightness(im).enhance(c.get("bright", 1.18))
    r, g, b = im.split(); k = c.get("warm", 1.0)          # 画面本来就暖（金色晨光）时 warm 调小，免得发橙
    r = r.point(lambda v: min(255, int(v * (1 + .08 * k) + 6 * k))); g = g.point(lambda v: min(255, int(v * (1 + .03 * k) + 3 * k))); b = b.point(lambda v: int(v * (1 - .10 * k)))
    im = Image.merge("RGB", (r, g, b))
    im = im.point(lambda v: int(255 * (v / 255) ** 0.85))          # 提亮暗部
    im = ImageEnhance.Color(im).enhance(c.get("sat", 1.12))
    return im.convert("RGBA")


def warm_text(im, xy, s, font, fill, shadow=(120, 66, 20), alpha=0.55, blur=12, anchor="mm"):
    m = Image.new("L", im.size, 0); ImageDraw.Draw(m).text(xy, s, font=font, fill=255, anchor=anchor)
    sh = Image.new("RGBA", im.size, shadow + (0,)); sh.putalpha(m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * alpha)))
    im.alpha_composite(sh, (0, 4))
    ImageDraw.Draw(im).text(xy, s, font=font, fill=fill, anchor=anchor)


# ---- G 阳光单图顶部两行标题
def style_g(frame, c):
    im = sunny(portrait(frame, c["cx"]), c)
    mode = c.get("mode", "glow"); y = c.get("y", 175); size = c.get("size", 108); step = c.get("step", 132)
    wt = c.get("weight", 900); mk = lambda z: noto(wt, z)
    if mode == "haze":
        o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(o)
        for yy in range(620): d.line([(0, yy), (W, yy)], fill=(255, 248, 232, int(215 * (1 - yy / 620) ** 1.3)))
        im.alpha_composite(o)
    for i, line in enumerate(c["lines"]):
        f = fit(mk, size, line, 960)
        if mode == "haze":
            ImageDraw.Draw(im).text((W / 2, y), line, font=f, fill=(78, 48, 22), anchor="mm")
        elif mode == "stroke":
            fill, stc = c["colors"][i]; sw = c.get("stroke", 9)
            m = Image.new("L", im.size, 0); ImageDraw.Draw(m).text((W / 2, y), line, font=f, fill=255, anchor="mm", stroke_width=sw)
            sh = Image.new("RGBA", im.size, (90, 50, 15, 0)); sh.putalpha(m.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * .45)))
            im.alpha_composite(sh, (0, 6))
            ImageDraw.Draw(im).text((W / 2, y), line, font=f, fill=tuple(fill), anchor="mm", stroke_width=sw, stroke_fill=tuple(stc))
        elif mode == "bar" and i == len(c["lines"]) - 1:
            label(im, W / 2, y, line, f, YELLOW, INK, padx=26, h=size + 34, radius=8)
        elif mode == "glow" and TEXT_MODE != "glow":
            pop_text(im, (W / 2, y), line, f)
        else:
            warm_text(im, (W / 2, y), line, f, WHITE, shadow=(96, 52, 14), alpha=0.9, blur=9)
            warm_text(im, (W / 2, y), line, f, WHITE, shadow=(96, 52, 14), alpha=0.5, blur=22)
        y += step
    if c.get("sub"):
        f = noto(700, 42); d = ImageDraw.Draw(im); tw = d.textlength(c["sub"], font=f); sy = y + 4
        bg = c.get("sub_bg", YELLOW); fg = c.get("sub_fg", INK)
        d.rounded_rectangle([W / 2 - tw / 2 - 24, sy - 33, W / 2 + tw / 2 + 24, sy + 33], radius=33 if c.get("pill") else 0, fill=tuple(bg))
        d.text((W / 2, sy), c["sub"], font=f, fill=tuple(fg), anchor="mm")
    return im


# ---- E 无缝双拼：两张横屏上下拼成 3:4，接缝处羽化过渡，不留黑条
def style_e(top, bottom, c):
    ov = c.get("feather", 160); hh = (H + ov) // 2
    a = land(top, W, hh, tuple(c.get("top_focus", [0.5, 0.5])))
    b = land(bottom, W, hh, tuple(c.get("bottom_focus", [0.5, 0.5])))
    im = Image.new("RGBA", (W, H)); im.alpha_composite(a, (0, 0))
    m = Image.new("L", (W, hh), 255); md = ImageDraw.Draw(m)
    for y in range(ov): md.line([(0, y), (W, y)], fill=int(255 * (y / ov) ** 1.2))
    b.putalpha(m); im.alpha_composite(b, (0, H - hh))
    seam = H - hh + ov // 2; y = c.get("text_y", seam)
    sunny_mode = c.get("grade") == "sunny"
    if sunny_mode:
        im = sunny(im, c)
        pop_text(im, (W / 2, y - 70), c["line1"], fit(lambda s: noto(c.get("weight", 900), s), 112, c["line1"], 980))
    else:
        shade(im, y - 260, y, 0, 120); shade(im, y, y + 260, 120, 0)
        text(im, (W / 2, y - 70), c["line1"], fit(lambda s: noto(900, s), 112, c["line1"], 980), WHITE)
    f = fit(lambda s: noto(900, s), 104, c["line2"], 900)
    label(im, W / 2, y + 70, c["line2"], f, tuple(c.get("hl", YELLOW)), INK, padx=28, h=128, radius=6)
    if c.get("corner"):
        f = noto(700, 32); tw = ImageDraw.Draw(im).textlength(c["corner"], font=f)
        label(im, 40 + tw / 2 + 22, 66, c["corner"], f, tuple(c.get("corner_bg", (0, 0, 0, 140))), WHITE, padx=22, h=58, radius=29)
    return im


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as fh:
        cfg = json.load(fh)
    base = os.path.dirname(os.path.abspath(sys.argv[1]))
    src = os.path.normpath(os.path.join(base, os.path.expanduser(cfg["source"])))
    out = os.path.normpath(os.path.join(base, os.path.expanduser(cfg.get("out_dir") or ".")))
    if not os.path.exists(src):
        sys.exit(f"找不到素材：{src}")
    os.makedirs(out, exist_ok=True); work = tempfile.mkdtemp(prefix="xhs_cover_"); made = []
    global TEXT_MODE
    styles = {"A": style_a, "B": style_b, "C": style_c, "F": style_f, "G": style_g}
    for c in cfg["covers"]:
        st = c["style"]; TEXT_MODE = c.get("text_mode", "shadow")
        if st == "E":
            im = style_e(grab(src, c["top"], work), grab(src, c["bottom"], work), c)
        elif st in styles:
            im = styles[st](grab(src, c["t"], work), c)
        else:
            sys.exit(f"不认识的封面样式：{st}（可用 A / B / C / E / F / G）")
        p = os.path.join(out, f"{c['name']}.png"); im.convert("RGB").save(p); made.append(p)
    tw, th, g = 360, 480, 24
    sheet = Image.new("RGB", (len(made) * (tw + g) + g, th + 2 * g + 50), (240, 240, 240)); sd = ImageDraw.Draw(sheet)
    for i, p in enumerate(made):
        x = g + i * (tw + g)
        sd.text((x + tw / 2, 34), os.path.basename(p)[:-4], font=noto(600, 22), fill=INK, anchor="mm")
        sheet.paste(Image.open(p).resize((tw, th), Image.LANCZOS), (x, 60))
    sheet.save(os.path.join(out, "封面-总览.jpg"), quality=92)
    print("\n".join(made))


if __name__ == "__main__":
    main()
