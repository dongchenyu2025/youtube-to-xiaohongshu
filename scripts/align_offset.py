#!/usr/bin/env python3
"""用音频互相关求两个版本的时间差（比如去广告后导出的版本 vs 原片）。
原片时间 = 版本 A 时间 + 偏移。去广告的版本里，每段广告之后偏移会变，所以要在选中片段附近测。
用法：python3 align_offset.py 版本A.mp4 原片.mp4 版本A里的时间点(秒) [搜索范围秒=300]
"""
import subprocess, sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass
import numpy as np

SR = 8000

def pcm(path, start, dur):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(max(start, 0)), "-t", str(dur), "-i", path,
                          "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    return (a - a.mean()) / (a.std() + 1e-6)

def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    a_path, b_path, t = sys.argv[1], sys.argv[2], float(sys.argv[3])
    rng = float(sys.argv[4]) if len(sys.argv) > 4 else 300
    snip = pcm(a_path, t, 20)
    b0 = max(0.0, t - rng)
    win = pcm(b_path, b0, 2 * rng + 20)
    n = len(win) + len(snip)
    corr = np.fft.irfft(np.fft.rfft(win, n) * np.conj(np.fft.rfft(snip, n)), n)[: len(win) - len(snip)]
    k = int(np.argmax(corr))
    conf = corr[k] / (np.std(corr) * 1 + 1e-6)
    off = b0 + k / SR - t
    print(f"偏移 {off:+.3f} 秒：原片时间 = 版本A时间 {'+' if off >= 0 else '−'} {abs(off):.3f}")
    print(f"可信度 {conf:.1f}（>10 基本可靠；偏低就换个时间点再测，或加大搜索范围）")

if __name__ == "__main__":
    main()
