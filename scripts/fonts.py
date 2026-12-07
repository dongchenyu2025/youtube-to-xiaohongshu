#!/usr/bin/env python3
"""字体查找（macOS / Windows / Linux 通用），给 make_video.py、make_covers.py、frames.py 共用。

规则：
  · 封面上的中文：一律用本 skill 自带的思源黑体（fonts/NotoSansSC-VariableFont_wght.ttf，可变字重，OFL 许可）。
  · 竖屏成片里的中文：macOS 用系统苹方；其他系统用自带的思源黑体。
  · 英文：macOS 用 Helvetica Neue；Windows 用 Arial；Linux 用 Liberation Sans / DejaVu Sans；都没有就用思源黑体。
  · 音标：思源黑体不带音标符号，按 Lucida Grande → Segoe UI → Arial → DejaVu Sans → Noto Sans 的顺序找一个带音标的；
    都没有时会提示一次，音标可能显示成方块（装一个 DejaVu Sans 就好）。
环境变量 XHS_FONTS=bundled：中文和英文不用系统字体，全部用自带的思源黑体（想让各系统出片一致，或排查字体问题时用）；
音标仍然找系统字体，因为思源黑体里没有。

直接运行本文件会打印当前实际用到的字体：python3 fonts.py
"""
import glob
import os
import sys

from PIL import ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
NOTO = os.path.normpath(os.path.join(HERE, "..", "fonts", "NotoSansSC-VariableFont_wght.ttf"))
ONLY_BUNDLED = os.environ.get("XHS_FONTS", "").lower() == "bundled"
WEIGHT = {"regular": 400, "medium": 500, "semibold": 600, "bold": 700}
WIN = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts").replace("\\", "/")
LINUX = ["/usr/share/fonts/**/{}", "/usr/local/share/fonts/**/{}", "~/.local/share/fonts/**/{}", "~/.fonts/**/{}"]
IPA_TEST = "ˈˌːəɪʃʒŋɔʊʌɜ"

_cache = {}
_warned = set()


def _warn(msg):
    if msg not in _warned:
        _warned.add(msg)
        print("⚠ " + msg, file=sys.stderr)


def _hit(patterns):
    """返回第一个存在的字体文件路径；XHS_FONTS=bundled 时一律返回 None。"""
    if ONLY_BUNDLED:
        return None
    for p in patterns:
        hits = sorted(glob.glob(os.path.expanduser(p), recursive=True))
        if hits:
            return hits[0]
    return None


def _linux(name):
    return [p.format(name) for p in LINUX]


def _face(path, family, style):
    """在 .ttc 字体集里按“字体族＋字重名”找序号（不同系统版本序号不一样，所以不写死）。"""
    key = (path, family, style)
    if key not in _cache:
        _cache[key] = None
        for i in range(64):
            try:
                f = ImageFont.truetype(path, 20, index=i)
            except Exception:
                break
            if f.getname() == (family, style):
                _cache[key] = i
                break
    return _cache[key]


def has_glyphs(font, text):
    """字体里有没有这些字符（和“缺字方块”的图形比较）。"""
    try:
        missing = bytes(font.getmask("\uffff"))
        return all(bytes(font.getmask(ch)) != missing for ch in text)
    except Exception:
        return False


def noto(weight, size):
    """自带的思源黑体，weight 是 100–900 的数字。"""
    if not os.path.exists(NOTO):
        sys.exit(f"缺少自带字体：{NOTO}\n请重新安装本 skill（fonts/ 文件夹要和 scripts/ 在同一层）。")
    f = ImageFont.truetype(NOTO, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        _warn("当前 Pillow 不支持可变字重，文字粗细会不对；请升级：python3 -m pip install -U pillow")
    return f


def cjk(size, weight="semibold"):
    """竖屏成片里的中文。weight：regular / medium / semibold。"""
    p = _hit(["/System/Library/AssetsV2/*/*/AssetData/PingFang.ttc", "/System/Library/Fonts/PingFang.ttc"])
    if p:
        i = _face(p, "PingFang SC", weight.capitalize())
        if i is not None:
            return ImageFont.truetype(p, size, index=i)
    return noto(WEIGHT[weight], size)


def latin(size, weight="regular"):
    """英文。weight：regular / bold。"""
    p = _hit(["/System/Library/Fonts/HelveticaNeue.ttc"])
    if p:
        i = _face(p, "Helvetica Neue", weight.capitalize())
        if i is not None:
            return ImageFont.truetype(p, size, index=i)
    names = {"regular": ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
             "bold": ["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"]}[weight]
    p = _hit([f"{WIN}/{names[0]}"] + _linux(names[1]) + _linux(names[2]))
    if p:
        return ImageFont.truetype(p, size)
    return noto(WEIGHT[weight], size)


def ipa(size):
    """音标。找第一个真的带音标符号的字体。"""
    cands = ["/System/Library/Fonts/LucidaGrande.ttc", f"{WIN}/segoeui.ttf", f"{WIN}/arial.ttf",
             "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf"]
    cands += _linux("DejaVuSans.ttf") + _linux("NotoSans-Regular.ttf") + _linux("LiberationSans-Regular.ttf")
    for pat in cands:                # 自带字体里没有音标，所以 XHS_FONTS=bundled 时音标也照常找系统字体
        for p in sorted(glob.glob(os.path.expanduser(pat), recursive=True)):
            try:
                f = ImageFont.truetype(p, size)
            except Exception:
                continue
            if has_glyphs(f, IPA_TEST):
                return f
    _warn("没找到带音标符号的字体，音标可能显示成方块。装一个 DejaVu Sans 即可"
          "（Linux：sudo apt install fonts-dejavu-core；或把 DejaVuSans.ttf 放进系统字体文件夹）。")
    return latin(size)


def serif_bold_italic(size):
    """封面样式 B 的英文（Georgia Bold Italic），没有就退回英文粗体。"""
    p = _hit(["/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf", f"{WIN}/georgiaz.ttf"]
             + _linux("LiberationSerif-BoldItalic.ttf") + _linux("DejaVuSerif-BoldItalic.ttf"))
    return ImageFont.truetype(p, size) if p else latin(size, "bold")


def describe():
    """当前实际用到的字体，check_env.py 用。"""
    def name(f):
        if os.path.normpath(f.path) == NOTO:
            return "思源黑体 Noto Sans SC（skill 自带，可变字重）"
        return "{} {}（{}）".format(*f.getname(), os.path.basename(f.path))
    ipa_font = ipa(28)
    return {
        "封面中文": name(noto(800, 40)),
        "成片中文": name(cjk(40)),
        "英文": name(latin(40, "bold")),
        "音标": name(ipa_font) + ("" if has_glyphs(ipa_font, IPA_TEST) else "  ← 不带音标符号"),
    }


if __name__ == "__main__":
    for k, v in describe().items():
        print(f"{k}：{v}")
