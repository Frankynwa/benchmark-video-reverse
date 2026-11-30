#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机器预识读（提速三件套）：自动提取台词、切点、字幕，产出 agent 裁决用草稿。

工具链（纯 CPU/ONNX，避开 Paddle 系对 50 系显卡的兼容坑）：
  - PySceneDetect（ContentDetector + AdaptiveDetector 并集）→ 硬切点
  - faster-whisper（large-v3-turbo, int8 CPU）→ 台词（含时间戳，自动语种）
  - RapidOCR（onnxruntime）→ grids_half 子图逐格字幕逐字抄

输出（每个视频两份）：
  tmpdata/auto_notes_<ID>.json  机器事实：shots / asr / ocr（原始证据）
  tmpdata/auto_draft_<ID>.json  half_one 结构草稿：台词/切点/字幕/时间轴已填，
                                who/hook/ending/props/scene 留空待 agent 裁决。
                                文件名刻意不叫 half_one_*，未经裁决不进合并。

用法：
  python3 server/auto_probe.py --all
  python3 server/auto_probe.py --id <ID>
  BENCHMARK_WHISPER_MODEL=<模型目录> python3 server/auto_probe.py --all

依赖：pip install faster-whisper scenedetect rapidocr-onnxruntime（注意 PyAV 需 <19，
faster-whisper 1.2.1 的 decode_audio 与 PyAV 19 的 open() 签名不兼容）。
whisper 模型可用 BENCHMARK_WHISPER_MODEL 指向本地目录（默认找 ~/models/faster-whisper-large-v3-turbo，
否则回退 large-v3-turbo 联网下载）。HF 链路 HEAD 请求被代理掐死时，用 curl -sL 纯 GET 手动拉仓库文件。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
CLIPS = EV / "clips"
GRIDS_HALF = EV / "grids_half"
TMP = Path(os.environ.get("BENCHMARK_TMP") or (ROOT / "tmpdata"))
COLS = ROWS = 4


def _default_model() -> str:
    env = os.environ.get("BENCHMARK_WHISPER_MODEL")
    if env:
        return env
    local = Path.home() / "models" / "faster-whisper-large-v3-turbo"
    return str(local) if (local / "model.bin").exists() else "large-v3-turbo"


def probe_duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=30)
    try:
        return round(float(r.stdout.strip()), 2)
    except Exception:
        return 0.0


def shot_cuts(path: Path) -> list[float]:
    """双检测器取并集；返回 >0 的切点时间（秒）。"""
    from scenedetect import detect, AdaptiveDetector, ContentDetector
    times: set[float] = set()
    for det in (ContentDetector(threshold=27.0), AdaptiveDetector()):
        for sc in detect(str(path), det):
            times.add(round(sc[0].seconds, 2))
    merged: list[float] = []
    for t in sorted(times):
        if not merged or t - merged[-1] > 0.4:
            merged.append(t)
    return [t for t in merged if t >= 0.3]


def asr_lines(model, path: Path) -> tuple[str, list[dict]]:
    segments, info = model.transcribe(str(path), vad_filter=True)
    lines = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
             for s in segments if s.text.strip()]
    return info.language, lines


def ocr_cells(vid: str) -> list[dict]:
    """对 grids_half/<id>_sub_*.jpg 4x4 逐格 OCR；返回 [{t, text}]，相邻重复留第一次。"""
    from rapidocr_onnxruntime import RapidOCR
    from PIL import Image
    ocr = RapidOCR()
    rows: list[dict] = []
    for img in sorted(GRIDS_HALF.glob(f"{vid}_sub_*.jpg")):
        im = Image.open(img)
        cw, ch = im.width / COLS, im.height / ROWS
        res, _ = ocr(str(img))
        cells: dict[int, dict] = {}
        for box, text, _conf in (res or []):
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            cx, cy = sum(xs) / 4, sum(ys) / 4
            idx = int(cy // ch) * COLS + int(cx // cw)
            c = cells.setdefault(idx, {"t": "", "parts": []})
            t = text.strip()
            if re.fullmatch(r"\d+(\.\d+)?s", t):
                c["t"] = t
            elif t:
                c["parts"].append((cy, t))
        for idx in sorted(cells):
            c = cells[idx]
            if c["t"]:
                rows.append({"t": c["t"],
                             "text": " ".join(x for _, x in sorted(c["parts"]))})
    rows.sort(key=lambda r: float(r["t"].rstrip("s")))
    out: list[dict] = []
    for r in rows:
        if not r["text"]:
            continue
        if out and out[-1]["text"] == r["text"]:
            continue
        out.append(r)
    return out


def build_draft(vid: str, duration: float, cuts: list[float], lang: str,
                asr: list[dict], ocr_rows: list[dict]) -> dict:
    edges = [0.0] + [c for c in cuts if 0 < c < duration] + ([duration] if duration else [])
    beats = []
    for i in range(len(edges) - 1):
        a, b = edges[i], edges[i + 1]
        lines = [{"who": "待定", "text": s["text"]}
                 for s in asr if a <= (s["start"] + s["end"]) / 2 < b]
        beats.append({"from": f"{a:.1f}s", "to": f"{b:.1f}s", "action": "",
                      "lines": lines, "camera": ""})
    subs = ocr_rows or [{"t": f"{s['start']:.1f}s", "text": s["text"]} for s in asr]
    return {
        "id": vid, "scene": "", "roles": "", "props": "",
        "subtitles": subs,
        "beats": beats,
        "cuts": [f"{c:.1f}s" for c in cuts],
        "ending": "", "hook": "",
        "_draft": "machine:scenedetect+faster-whisper+rapidocr",
        "_asr_lang": lang,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    ids = a.id
    if a.all or not ids:
        ds = EV / "dataset.json"
        if ds.exists():
            ids = [v["id"] for v in json.loads(ds.read_text(encoding="utf-8"))["videos"]]
        else:
            ids = sorted(p.stem for p in CLIPS.glob("*.mp4"))
    TMP.mkdir(parents=True, exist_ok=True)

    from faster_whisper import WhisperModel
    model = WhisperModel(_default_model(), device="cpu", compute_type="int8",
                         cpu_threads=min(8, os.cpu_count() or 8))  # 实测 27s 片 15s→8s

    for vid in ids:
        clip = CLIPS / f"{vid}.mp4"
        if not clip.exists():
            print(f"[skip] 无片源 {vid}")
            continue
        dur = probe_duration(clip)
        cuts = shot_cuts(clip)
        lang, asr = asr_lines(model, clip)
        ocr_rows = ocr_cells(vid) if list(GRIDS_HALF.glob(f"{vid}_sub_*.jpg")) else []
        notes = {"id": vid, "duration": dur, "shots": cuts,
                 "asr_lang": lang, "asr": asr, "ocr": ocr_rows}
        draft = build_draft(vid, dur, cuts, lang, asr, ocr_rows)
        (TMP / f"auto_notes_{vid}.json").write_text(
            json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
        (TMP / f"auto_draft_{vid}.json").write_text(
            json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
        n_sub = len(draft["subtitles"])
        n_lines = sum(len(b["lines"]) for b in draft["beats"])
        print(f"[ok] {vid}: 切点 {len(cuts)} / ASR {len(asr)} 段({lang}) / 字幕 {n_sub} 句 / beats {len(draft['beats'])} 段 {n_lines} 台词行")


if __name__ == "__main__":
    main()
