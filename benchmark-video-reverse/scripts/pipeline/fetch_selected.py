#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载 multi_account.json 里入选的视频（已有片源的跳过），并探测元数据。"""
from __future__ import annotations
import json, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
CLIPS = EV / "clips"
META = EV / "meta"
SEL = EV / "multi_account.json"
YTDLP = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
FFPROBE = shutil.which("ffprobe") or str(Path.home() / ".local/bin/ffprobe")

# 只下载质量达标的账号（账号分>=40 或 入选>=10条）
MIN_SCORE = 40


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception:
        return -1, "", "timeout"


def main():
    d = json.loads(SEL.read_text(encoding="utf-8"))
    targets = []
    for a in d["accounts"]:
        if a["score"] < MIN_SCORE and len(a["videos"]) < 10:
            print(f"[skip] @{a['name']} 账号分{a['score']}，视频{len(a['videos'])}条")
            continue
        for v in a["videos"]:
            targets.append((a["name"], v))
    print(f"待下载 {len(targets)} 条")
    ok = 0
    for name, v in targets:
        vid = v["id"]
        dst = CLIPS / f"{vid}.mp4"
        if dst.exists() and dst.stat().st_size > 100_000:
            print(f"[have] {vid} @{name}")
            ok += 1
            continue
        code, _, err = run([YTDLP, "-q", "--no-warnings", "--no-progress",
                            "-f", "best[ext=mp4]/best", "-o", str(dst),
                            f"https://www.toutiao.com/video/{vid}/"], timeout=150)
        good = dst.exists() and dst.stat().st_size > 100_000
        print(f"[{'OK' if good else 'FAIL'}] {vid} @{name} {v['views']}播 {v['likes']}赞")
        if good:
            ok += 1
    print(f"完成：{ok}/{len(targets)} 条片源就绪")


if __name__ == "__main__":
    main()
