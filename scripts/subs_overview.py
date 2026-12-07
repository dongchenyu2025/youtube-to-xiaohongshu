#!/usr/bin/env python3
"""字幕审核＋选段用的概览。
支持：一个双语 SRT（每条上英下中或上中下英）、或英文 SRT＋中文 SRT 两个文件（按时间配对）。
输出：
  1. 问题清单：时间重叠、过短/过长、缺中文、单行过长（竖屏模板一行放不下，要拆）
  2. 按分钟分段的紧凑全文（时间 + 英文 + 中文），用来读内容、找主题完整的段落
用法：python3 subs_overview.py 英文或双语.srt [中文.srt] [--from 秒] [--to 秒]
"""
import re, sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

def parse(path):
    txt = open(path, encoding="utf-8-sig").read().replace("\r", "")
    out = []
    for blk in re.split(r"\n\s*\n", txt.strip()):
        ls = blk.strip().split("\n")
        m = next((re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", l) for l in ls if "-->" in l), None)
        if not m:
            continue
        g = list(map(int, m.groups()))
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000; e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = [l for l in ls[ls.index(next(l for l in ls if "-->" in l)) + 1:] if l.strip()]
        out.append([s, e, body])
    return out

def is_zh(s): return len(re.findall(r"[一-鿿]", s)) > len(s) * 0.2

def fmt(t): return f"{int(t // 60):02d}:{t % 60:05.2f}"

def main():
    args = [a for a in sys.argv[1:]]
    lo = float(args[args.index("--from") + 1]) if "--from" in args else 0
    hi = float(args[args.index("--to") + 1]) if "--to" in args else 1e9
    files = [a for a in args if a.endswith(".srt")]
    if not files:
        sys.exit(__doc__)
    cues = []
    for s, e, body in parse(files[0]):
        en = " ".join(l for l in body if not is_zh(l)); zh = " ".join(l for l in body if is_zh(l))
        cues.append([s, e, en, zh])
    if len(files) > 1:
        zhs = parse(files[1])
        for c in cues:
            best = max(zhs, key=lambda z: min(c[1], z[1]) - max(c[0], z[0]), default=None)
            if best and min(c[1], best[1]) - max(c[0], best[0]) > 0:
                c[3] = " ".join(best[2])
    cues = [c for c in cues if lo <= c[0] <= hi]
    has_zh = any(c[3] for c in cues)      # 整份都没有中文（还没翻译）时不逐条报“缺中文”
    issues = []
    for i, (s, e, en, zh) in enumerate(cues):
        tag = f"{fmt(s)}"
        if i + 1 < len(cues) and cues[i + 1][0] < e - 0.05:
            issues.append(f"{tag} 和下一条时间重叠 {e - cues[i + 1][0]:.2f}s")
        if e - s < 0.8: issues.append(f"{tag} 只有 {e - s:.2f}s，太短")
        if e - s > 8: issues.append(f"{tag} 长达 {e - s:.1f}s，竖屏里要拆成几条")
        if has_zh and not zh: issues.append(f"{tag} 缺中文")
        if len(en) > 62: issues.append(f"{tag} 英文 {len(en)} 字符，竖屏一行放不下，要拆")
        if len(re.sub(r'\s', '', zh)) > 22: issues.append(f"{tag} 中文 {len(zh)} 字，竖屏一行放不下，要拆")
    if cues and not has_zh:
        issues.append("整份字幕没有中文：选定片段后只翻译选中的那一段")
    print(f"共 {len(cues)} 条，{fmt(cues[0][0]) if cues else ''} – {fmt(cues[-1][1]) if cues else ''}")
    print(f"\n## 问题（{len(issues)}）")
    for x in issues: print("  ·", x)
    print("\n## 全文")
    last_min = -1
    for s, e, en, zh in cues:
        if int(s // 60) != last_min:
            last_min = int(s // 60); print(f"\n--- {last_min} 分 ---")
        print(f"[{s:7.2f}–{e:7.2f}] {en}\n{'':19}{zh}")

if __name__ == "__main__":
    main()
