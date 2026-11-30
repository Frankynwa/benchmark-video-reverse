#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在目标工作区安装「对标视频逆向流水线」骨架。

用法：
  python3 bootstrap.py <workspace>              # 只安装脚本骨架
  python3 bootstrap.py <workspace> --run all    # 安装并跑完整流水线（不含识读）

脚本固定假设：脚本位于 <workspace>/server/，数据在 <workspace>/references/evidence/。
本脚本把 skill 内的 pipeline/ 复制到 <workspace>/server/，static/ 复制到
<workspace>/server/static/，并建好所有数据子目录。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPELINE = HERE / "pipeline"
STATIC = HERE / "static"


def install(ws: Path) -> None:
    server = ws / "server"
    server.mkdir(parents=True, exist_ok=True)
    for f in PIPELINE.iterdir():
        if f.is_file():
            shutil.copy2(f, server / f.name)
    sd = server / "static"
    sd.mkdir(parents=True, exist_ok=True)
    for f in STATIC.iterdir():
        if f.is_file():
            shutil.copy2(f, sd / f.name)
    ev = ws / "references" / "evidence"
    for sub in ("clips", "grids", "grids_half", "thumbs", "meta", "hypit"):
        (ev / sub).mkdir(parents=True, exist_ok=True)
    (ws / "hypit" / "svml").mkdir(parents=True, exist_ok=True)
    (ws / "tmpdata").mkdir(parents=True, exist_ok=True)
    print(f"[ok] 骨架已安装到 {ws}")
    print(f"     server/ 脚本 {len(list(server.glob('*.py')))} 个，static/ {len(list(sd.iterdir()))} 个文件")


def run(ws: Path, stage: str) -> None:
    server = ws / "server"
    py = sys.executable
    steps = {
        # 采集：Playwright 渲染 + yt-dlp 下载 + ffprobe 实测
        "collect": [[py, str(server / "collector.py"), "--limit", "24", "--scrolls", "8"]],
        # 0.5s 抽帧网格（识读依据）
        "frames": [[py, str(server / "frame_probe.py"), "--all", "--step", "0.5", "--workers", "4"]],
        # Hypit 实测（可选存档）
        "hypit": [[py, str(server / "hypit_probe.py")], [py, str(server / "hypit_reverse.py")]],
        # 合并识读 → 生成分析 → 生成网页与 Markdown
        "build": [[py, str(server / "merge_half_notes.py")],
                  [py, str(server / "check_speakers.py")],
                  [py, str(server / "analyzer.py")],
                  [py, str(server / "snapshot.py")]],
    }
    if stage == "all":
        if not (ws / "references" / "evidence" / "dataset.json").exists():
            raise SystemExit("all 需要已有 dataset.json（frames 依赖）；全新工作区请先 --run collect")
        chain = steps["frames"] + steps["build"]  # collect 单独跑，避免误触发重复下载
    else:
        chain = steps.get(stage)
        if chain is None:
            raise SystemExit(f"未知阶段 {stage}，可选：collect/frames/hypit/build/all")
    for cmd in chain:
        print(f"\n$ {' '.join(cmd)}")
        subprocess.run(cmd, cwd=str(ws), check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("workspace", type=Path, help="目标工作区目录")
    ap.add_argument("--run", choices=["collect", "frames", "hypit", "build", "all"],
                    help="安装后执行的阶段（识读阶段需 agent 看图，另行执行）")
    a = ap.parse_args()
    ws = a.workspace.resolve()
    install(ws)
    if a.run:
        run(ws, a.run)


if __name__ == "__main__":
    main()
