#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 0.5s 抽帧重建逆向证据（后端脚本，前端不碰）。

原来的 grids/ 是 1 秒 1 帧，会漏掉镜头来回切、字幕换句、道具递换，
导致逆向提示词把不同时刻的事实拼成一条错误的动作链。本脚本输出两套
可识读网格：

  grids_half/<id>_scene_1.jpg / _scene_2.jpg  整幅画面（4x4，每格 0.5s）
  grids_half/<id>_sub_1.jpg   / _sub_2.jpg    画面下半部放大（专门读字幕）

每格左上角标该帧的真实时间码。单帧 PNG 只放临时目录，拼完即删。
用法：
  python3 server/frame_probe.py --id 7705621838088372258
  python3 server/frame_probe.py --all
  python3 server/frame_probe.py --all --step 0.5 --workers 4
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
CLIPS = EV / "clips"
OUT = EV / "grids_half"
COLS = ROWS = 4
CELL_W, CELL_H = 240, 426          # 整幅画面每格 9:16
SUB_W, SUB_H = 480, 324           # 字幕区每格放大后的尺寸
FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font(size: int):
    from PIL import ImageFont
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _label(im: Image.Image, text: str) -> Image.Image:
    d = ImageDraw.Draw(im)
    f = _font(max(14, int(im.width * 0.075)))
    box = d.textbbox((0, 0), text, font=f)
    w, h = box[2] - box[0] + 10, box[3] - box[1] + 8
    d.rectangle((4, 4, 4 + w, 4 + h), fill=(0, 0, 0))
    d.text((9, 5), text, font=f, fill=(255, 235, 60))
    return im


def _tile(items: list[Image.Image], cw: int, ch: int, path: Path) -> None:
    sheet = Image.new("RGB", (COLS * cw, ROWS * ch), (24, 28, 36))
    for i, im in enumerate(items[: COLS * ROWS]):
        sheet.paste(im, ((i % COLS) * cw, (i // COLS) * ch))
    sheet.save(path, quality=90, subsampling=0)
    print("  ", path.name, f"{sheet.width}x{sheet.height}")


def build_one(vid: str, step: float = 0.5, sub_step: float | None = None) -> bool:
    src = CLIPS / f"{vid}.mp4"
    if not src.exists():
        print(f"[skip] 无原片 {vid}")
        return False
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f"fp_{vid}_"))
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
             "-vf", f"fps={1 / step:.6f}", "-q:v", "2", str(tmp / "f_%05d.png")],
            check=True,
        )
        frames = sorted(tmp.glob("f_*.png"))
        sub_every = max(1, round((sub_step or step) / step))  # sub 网格可降密（硬切规则只约束 scene）
        if not frames:
            print(f"[skip] 抽帧为空 {vid}")
            return False
        scene: list[Image.Image] = []
        subs: list[Image.Image] = []
        for i, p in enumerate(frames):
            im = Image.open(p).convert("RGB")
            w, h = im.size
            t = f"{i * step:.1f}s"
            a = _label(im.resize((CELL_W, CELL_H), Image.LANCZOS), t)
            scene.append(a)
            # 字幕带：画面 55%–93% 高度，放大到可读尺寸
            if i % sub_every == 0:
                crop = im.crop((0, int(h * 0.55), w, int(h * 0.93)))
                b = _label(crop.resize((SUB_W, SUB_H), Image.LANCZOS), t)
                subs.append(b)
        per = COLS * ROWS
        for part in range((len(frames) + per - 1) // per):
            sl = slice(part * per, (part + 1) * per)
            n = part + 1
            _tile(scene[sl], CELL_W, CELL_H, OUT / f"{vid}_scene_{n}.jpg")
            _tile(subs[sl], SUB_W, SUB_H, OUT / f"{vid}_sub_{n}.jpg")
        print(f"[ok] {vid}: {len(frames)} 帧 / 步长 {step}s")
        # 前端卡片海报/缩略图：原只有 collector 产；手工导入片源时缺失会导致
        # /media/grids 与 /media/thumbs 404。此处用首帧补两张，幂等。
        for d in (EV / "grids", EV / "thumbs"):
            d.mkdir(parents=True, exist_ok=True)
            poster = d / f"{vid}.jpg"
            if not poster.exists():
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                     "-frames:v", "1", "-q:v", "3", str(poster)],
                    check=False,
                )
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def build_hero(vid: str) -> bool:
    """截「最强一格」帧 → evidence/hero/<id>.jpg（Seedance 首帧可选爆点直给）。"""
    import seedance_prompt as sp
    hn = (sp.half_notes() or {}).get(vid) or {}
    t = sp._hero_t(hn, "best")  # 与提示词首帧行同一套定位逻辑（单源）
    if t is None:
        print(f"[hero] {vid}: 无法从 hook/beats 定位最强格，跳过")
        return False
    dest = EV / "hero" / f"{vid}.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", str(CLIPS / f"{vid}.mp4"),
                        "-frames:v", "1", "-q:v", "2", str(dest)], capture_output=True)
    if r.returncode == 0 and dest.exists():
        print(f"[hero] {vid}: {t:.1f}s → {dest.name} {dest.stat().st_size // 1024} KB")
        return True
    print(f"[hero] {vid}: 截帧失败")
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--step", type=float, default=0.5)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--hero", action="store_true", help="只截最强一格帧（需识读笔记），输出 evidence/hero/<id>.jpg")
    ap.add_argument("--sub-step", type=float, default=None,
                    help="sub 字幕网格采样间隔（默认同 --step；长视频可调大降识读量，scene 不受影响）")
    a = ap.parse_args()
    ids = a.id
    if not a.all and not ids:
        ap.print_usage()
        raise SystemExit("请指定 --id <ID> 或 --all（--all 在 dataset.json 缺失时回退扫 clips/*.mp4）")
    if a.all or not ids:
        ds = EV / "dataset.json"
        if ds.exists():
            ids = [v["id"] for v in json.loads(ds.read_text(encoding="utf-8"))["videos"]]
        else:
            ids = sorted(p.stem for p in CLIPS.glob("*.mp4"))

    if a.hero:
        for x in ids:
            build_hero(x)
        return

    def _safe(x):
        try:
            return build_one(x, a.step, a.sub_step)
        except Exception as exc:  # 单条失败不拖垮整批
            print(f"[fail] {x}: {exc}")
            return False

    if len(ids) == 1:
        _safe(ids[0])
    else:
        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            res = list(ex.map(_safe, ids))
        print(f"完成 {sum(res)}/{len(ids)} 条，输出目录 {OUT}")


if __name__ == "__main__":
    main()
