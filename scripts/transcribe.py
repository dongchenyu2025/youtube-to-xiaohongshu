#!/usr/bin/env python3
"""把素材文件夹里的视频变成英文字幕（English.srt）和逐词时间（words.json）。不需要任何 API Key。

    python3 transcribe.py make  <素材文件夹> [--engine auto|youtube|whisper] [--model 模型名] [--video 视频路径]
    python3 transcribe.py words <素材文件夹> --from 秒 --to 秒
    python3 transcribe.py audio <素材文件夹> --from 秒 --to 秒 [--out 输出.wav]

make 默认（--engine auto）按下面的顺序取字幕，前一个有就不用后一个：
  1. 作者上传的 YouTube 字幕（youtube-manual.json3）：文字准，没有逐词时间。
  2. YouTube 自动字幕（youtube-auto.json3）：有逐词时间，多半没有标点，会有识别错误；
     标点、断句、错词由 Agent 在选定片段后自己修。
  3. 本机 Whisper（兜底）：只有前两个都没有时才用，而且要本机装了 mlx-whisper 或 faster-whisper。
     典型情况：视频没有 YouTube 字幕，或者 YouTube 下载被拦、视频是用户自己给的本地文件。
--engine whisper：不管有没有 YouTube 字幕都用本机 Whisper 重新转写（用户明确说字幕不准时用）。
--engine youtube：只用 YouTube 字幕。
YouTube 自动字幕只要存在，它的逐词时间总会存进 words.json。

输出（都在素材文件夹里）：
  English.srt   按句断好的英文字幕。来源是“YouTube 自动字幕且没有标点”时，只能按停顿粗分，
                脚本会明说；选定片段后要由你（Agent）给那一段补标点、按句重新断。
  words.json    {"youtube": [[词, 开始秒, 结束秒], …], "whisper": […]}，有哪个来源就有哪个键。

words：列出某个时间段里每个词的开始时间，拆长句、定每句起止时间时用。
audio：把某个时间段的声音导出成 16k 单声道 wav，给能听音频的 Agent 自己核对，或者发给用户听。
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

ABBR = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "etc.", "e.g.", "i.e."}
SOFT_CH, SOFT_W = 120, 28
CLAUSE = re.compile(r"^(and|but|because|so|if|when|which|who|that|or|where|while|until|as)$", re.I)
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".m4v", ".webm")


def norm(t):
    return re.sub(r"[^\w']", "", t.lower())


def join(ts):
    return re.sub(r"\s+([,.?!])", r"\1", " ".join(t[0] for t in ts))


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


# ---------- 来源 ----------
def youtube_words(path):
    """YouTube 自动字幕 json3 → [[词, 开始, 结束]]。json3 只有每个词的开始时间，结束时间是估的。"""
    with open(path, encoding="utf-8") as f:
        events = json.load(f).get("events", [])
    out = []
    for e in events:
        t0 = e.get("tStartMs", 0)
        for s in e.get("segs") or []:
            for k, txt in enumerate(s.get("utf8", "").split()):
                if txt.startswith("[") or txt.endswith("]"):       # [Music]、[Applause]、[ __ ]
                    continue
                out.append([txt, round((t0 + s.get("tOffsetMs", 0)) / 1000.0 + 0.001 * k, 3), None])
    out.sort(key=lambda w: w[1])
    for i, w in enumerate(out):
        est = w[1] + min(1.2, 0.25 + 0.07 * len(w[0]))
        nxt = out[i + 1][1] if i + 1 < len(out) else est
        w[2] = round(max(w[1] + 0.05, min(est, nxt)), 3)
    return out


def manual_cues(path):
    """作者上传的字幕 json3 → [[开始, 结束, 文字]]。"""
    with open(path, encoding="utf-8") as f:
        events = json.load(f).get("events", [])
    cues = []
    for e in events:
        txt = re.sub(r"\s+", " ", "".join(s.get("utf8", "") for s in e.get("segs") or [])).strip()
        if not txt:
            continue
        s = e.get("tStartMs", 0) / 1000.0
        cues.append([round(s, 3), round(s + e.get("dDurationMs", 2000) / 1000.0, 3), txt])
    return cues


def whisper_engine():
    """返回本机可用的 Whisper：'mlx' / 'faster' / None。"""
    try:
        import mlx_whisper  # noqa: F401
        return "mlx"
    except Exception:
        pass
    try:
        import faster_whisper  # noqa: F401
        return "faster"
    except Exception:
        return None


def whisper_words(video, model):
    eng = whisper_engine()
    if not eng:
        sys.exit("本机没有装 Whisper。两个办法：\n"
                 "  · 有 YouTube 字幕就直接用：去掉 --engine whisper；\n"
                 "  · 装本地转写（先征得用户同意，会下载几百 MB 到 1.6 GB 的模型）：\n"
                 "      苹果芯片 Mac：python3 -m pip install mlx-whisper\n"
                 "      其他电脑：    python3 -m pip install faster-whisper")
    wav = os.path.join(tempfile.mkdtemp(prefix="xhs_asr_"), "audio.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", wav], check=True)
    if eng == "mlx":
        import mlx_whisper
        name = model or "mlx-community/whisper-large-v3-turbo"
        print(f"本地转写：mlx-whisper，模型 {name}（第一次会先下载模型）")
        r = mlx_whisper.transcribe(wav, path_or_hf_repo=name, language="en", word_timestamps=True)
        raw = [(w["word"], w["start"], w["end"]) for seg in r["segments"] for w in seg.get("words", [])]
    else:
        from faster_whisper import WhisperModel
        name = model or "small.en"
        print(f"本地转写：faster-whisper，模型 {name}（第一次会先下载模型；想更准可加 --model large-v3-turbo，会更慢）")
        try:
            m = WhisperModel(name, device="auto", compute_type="auto")
        except Exception:
            m = WhisperModel(name, device="cpu", compute_type="int8")
        segs, _ = m.transcribe(wav, language="en", word_timestamps=True, vad_filter=True)
        raw = [(w.word, w.start, w.end) for seg in segs for w in (seg.words or [])]
    return eng, name, [[t.strip(), round(float(s), 3), round(float(e), 3)] for t, s, e in raw if t.strip()]


# ---------- 断句 ----------
def punctuated(words):
    ends = sum(1 for w in words if re.search(r"[.?!]$", w[0]))
    return ends >= 3 and ends / max(1, len(words)) >= 0.02


def split_long(ts):
    """超长句在分号/冒号、逗号＋从句连词、逗号、从句连词前切，两侧各 ≥6 词、≥2 秒。"""
    s = join(ts)
    if (len(s) <= SOFT_CH and len(ts) <= SOFT_W) or len(ts) < 12:
        return [ts]
    best = None
    for i in range(6, len(ts) - 5):
        left, right = ts[:i], ts[i:]
        if left[-1][2] - left[0][1] < 2 or right[-1][2] - right[0][1] < 2:
            continue
        lw = left[-1][0]
        if re.search(r"[;:]$", lw):
            score = 0
        elif lw.endswith(",") and CLAUSE.match(norm(right[0][0])):
            score = 1
        elif lw.endswith(",") or re.search(r"[—-]$", lw):
            score = 2
        elif CLAUSE.match(norm(right[0][0])):
            score = 3
        else:
            continue
        key = (score, abs(len(join(left)) - len(join(right))))
        if best is None or key < best[0]:
            best = (key, i)
    if best is None:
        return [ts]
    return split_long(ts[:best[1]]) + split_long(ts[best[1]:])


def sentence_cues(words):
    """有标点：一条字幕一句完整的话，句末标点处断开。"""
    cues, cur = [], []
    for k, w in enumerate(words):
        cur.append(w)
        end = re.search(r"[.?!…][\"”')]?$", w[0]) and w[0].lower() not in ABBR
        if end or k + 1 == len(words):
            for part in split_long(cur):
                cues.append([part[0][1], part[-1][2], join(part)])
            cur = []
    return cues


def pause_cues(words):
    """没有标点：只能按停顿粗分，给读内容、选片段用。"""
    cues, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        pause = nxt[1] - w[2] if nxt else 99
        if pause >= 0.6 or (len(cur) >= 8 and pause >= 0.25) or len(cur) >= 16:
            cues.append([cur[0][1], cur[-1][2], join(cur)])
            cur = []
    return cues


def no_overlap(cues):
    cues = [c for c in cues if c[2].strip()]
    for i in range(len(cues) - 1):
        if cues[i][1] > cues[i + 1][0]:
            cues[i][1] = cues[i + 1][0]
    return [c for c in cues if c[1] > c[0]]


# ---------- 命令 ----------
def find_video(folder, explicit):
    if explicit:
        return explicit
    src = os.path.join(folder, "source.json")
    if os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            v = os.path.join(folder, json.load(f).get("video", ""))
        if os.path.isfile(v):
            return v
    hits = [p for p in sorted(glob.glob(os.path.join(glob.escape(folder), "*"))) if p.lower().endswith(VIDEO_EXT)]
    if len(hits) == 1:
        return hits[0]
    sys.exit("素材文件夹里没找到视频，或者有不止一个；用 --video 指明用哪个。")


def cmd_make(a):
    folder = os.path.abspath(a.folder)
    auto, manual = os.path.join(folder, "youtube-auto.json3"), os.path.join(folder, "youtube-manual.json3")
    words = {}
    if os.path.exists(auto):
        words["youtube"] = youtube_words(auto)
    has_youtube = os.path.exists(manual) or bool(words.get("youtube"))
    # Whisper 只做兜底：有 YouTube 字幕就不用它；用户明确要求（--engine whisper）时才强制用
    use_whisper = a.engine == "whisper" or (a.engine == "auto" and not has_youtube and whisper_engine())
    note = ""
    if use_whisper:
        eng, name, words["whisper"] = whisper_words(find_video(folder, a.video), a.model)
        cues, source = sentence_cues(words["whisper"]), f"本机 Whisper（{eng}，{name}）"
    elif os.path.exists(manual):
        cues, source = manual_cues(manual), "作者上传的 YouTube 字幕"
        note = "文字是作者自己传的，一般很准；没有逐词时间，拆句时用 words 命令看 YouTube 自动字幕的逐词时间。"
    elif words.get("youtube"):
        if punctuated(words["youtube"]):
            cues, source = sentence_cues(words["youtube"]), "YouTube 自动字幕（带标点）"
            note = "是机器识别的，可能有错词；选定片段后逐句核对。"
        else:
            cues, source = pause_cues(words["youtube"]), "YouTube 自动字幕（没有标点，按停顿粗分）"
            note = ("这份只够用来读内容、选片段。选定片段后，由你给那一段补标点、改大小写、按句重新断，"
                    "起止时间用 words 命令查；拿不准的词用 audio 命令导出声音核对（你听不了就列给用户）。")
    else:
        sys.exit("没有任何字幕来源：素材文件夹里没有 YouTube 字幕，本机也没装 Whisper。请用户三选一：\n"
                 "  1. 自己提供这条视频的英文 SRT（放进素材文件夹，之后不用再跑本命令）；\n"
                 "  2. 同意装本地转写：苹果芯片 Mac 用 python3 -m pip install mlx-whisper，"
                 "其他电脑用 python3 -m pip install faster-whisper（第一次用会下载几百 MB 到 1.6 GB 的模型）；\n"
                 "  3. 如果是 YouTube 下载被拦导致没有字幕：解决登录验证后重跑 fetch.py。")
    cues = no_overlap(cues)
    with open(os.path.join(folder, "English.srt"), "w", encoding="utf-8") as f:
        for i, (s, e, t) in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(s)} --> {srt_time(e)}\n{t}\n\n")
    with open(os.path.join(folder, "words.json"), "w", encoding="utf-8") as f:
        json.dump(words, f, ensure_ascii=False)
    print(f"字幕来源：{source}")
    print(f"English.srt：{len(cues)} 条；words.json：" + "、".join(f"{k} {len(v)} 词" for k, v in words.items()) if words
          else f"English.srt：{len(cues)} 条；没有逐词时间")
    if note:
        print("注意：" + note)
    print(os.path.join(folder, "English.srt"))


def cmd_words(a):
    path = os.path.join(os.path.abspath(a.folder), "words.json")
    if not os.path.exists(path):
        sys.exit("还没有 words.json，先跑 transcribe.py make。")
    with open(path, encoding="utf-8") as f:
        words = json.load(f)
    if not words:
        sys.exit("words.json 是空的：这条视频没有逐词时间（没有 YouTube 自动字幕，也没用 Whisper）。")
    label = {"whisper": "本机 Whisper", "youtube": "YouTube 自动字幕（结束时间是估的，开始时间可用）"}
    for k, ws in words.items():
        sel = [w for w in ws if a.start <= w[1] <= a.end]
        print(f"## {label.get(k, k)}：{a.start:g}–{a.end:g} 秒，{len(sel)} 词")
        for i in range(0, len(sel), 8):
            print("  " + "  ".join(f"{w[1]:.2f} {w[0]}" for w in sel[i:i + 8]))
        print()


def cmd_audio(a):
    folder = os.path.abspath(a.folder)
    video = find_video(folder, a.video)
    if a.end <= a.start:
        sys.exit("--to 要比 --from 大。")
    out = os.path.abspath(a.out) if a.out else os.path.join(folder, f"核对音频-{a.start:g}-{a.end:g}.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a.start:.3f}", "-t", f"{a.end - a.start:.3f}", "-i", video,
                    "-vn", "-ac", "1", "-ar", "16000", out], check=True)
    print(out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="生成 English.srt 和 words.json")
    m.add_argument("folder")
    m.add_argument("--engine", choices=["auto", "youtube", "whisper"], default="auto")
    m.add_argument("--model", help="Whisper 模型名；不填用默认")
    m.add_argument("--video", help="素材文件夹里有多个视频时指明用哪个")
    m.set_defaults(fn=cmd_make)
    w = sub.add_parser("words", help="列出一段时间里每个词的开始时间")
    w.add_argument("folder")
    w.add_argument("--from", dest="start", type=float, required=True)
    w.add_argument("--to", dest="end", type=float, required=True)
    w.set_defaults(fn=cmd_words)
    au = sub.add_parser("audio", help="导出一段时间的声音（wav），核对字幕用")
    au.add_argument("folder")
    au.add_argument("--from", dest="start", type=float, required=True)
    au.add_argument("--to", dest="end", type=float, required=True)
    au.add_argument("--out", help="输出路径，默认存在素材文件夹里")
    au.add_argument("--video", help="素材文件夹里有多个视频时指明用哪个")
    au.set_defaults(fn=cmd_audio)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
