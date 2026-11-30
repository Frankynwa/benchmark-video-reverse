#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 multi_account.json 入选的新账号视频并入 dataset.json（带账号归属与热度指标）。

已有的 36 条原账号视频保留；新视频补 account / heat_score / views / likes / comments
字段并实测片源参数。供 analyzer 按账号分组展示。
"""
from __future__ import annotations
import json, subprocess, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
DATASET = EV / "dataset.json"
SEL = EV / "multi_account.json"
CLIPS = EV / "clips"
GRIDS = EV / "grids"
FFPROBE = shutil.which("ffprobe") or str(Path.home() / ".local/bin/ffprobe")


def probe(vid: str) -> dict:
    p = CLIPS / f"{vid}.mp4"
    if not p.exists():
        return {}
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                            "format=duration,size:stream=width,height,r_frame_rate,codec_name",
                            "-of", "json", str(p)], capture_output=True, text=True, timeout=40)
        d = json.loads(r.stdout)
        v = next((s for s in d.get("streams", []) if s.get("width")), {})
        fps = v.get("r_frame_rate", "0/1")
        try:
            a, b = fps.split("/")
            fps_val = round(float(a) / float(b), 2)
        except Exception:
            fps_val = 0
        return {"duration": round(float(d.get("format", {}).get("duration", 0)), 2),
                "file_size": int(d.get("format", {}).get("size", 0)),
                "width": v.get("width"), "height": v.get("height"), "fps": fps_val,
                "vcodec": v.get("codec_name")}
    except Exception:
        return {}


def main():
    ds = json.loads(DATASET.read_text(encoding="utf-8"))
    sel = json.loads(SEL.read_text(encoding="utf-8"))
    existing = {v["id"] for v in ds["videos"]}
    for a in sel["accounts"]:
        for v in a["videos"]:
            if v["id"] in existing:
                # 原账号视频：补账号归属
                for dv in ds["videos"]:
                    if dv["id"] == v["id"]:
                        dv.setdefault("account", a["name"])
                        dv.setdefault("heat_score", v["score"])
                continue
            info = probe(v["id"])
            ds["videos"].append({
                "id": v["id"], "title": v["title"],
                "clean_title": v["title"].replace("#", " #").split("#")[0].strip(),
                "url": f"https://www.toutiao.com/video/{v['id']}/",
                "duration_label": f"00:{int(v['duration']):02d}" if v.get("duration") else "",
                "plays": v["views"], "duration": info.get("duration") or v.get("duration"),
                "view_count": v["views"], "like_count": v["likes"], "comment_count": v["comments"],
                "release_date": v.get("release_date"),
                "width": info.get("width"), "height": info.get("height"), "fps": info.get("fps"),
                "file_size": info.get("file_size"),
                "has_clip": (CLIPS / f"{v['id']}.mp4").exists(),
                "grid": f"grids/{v['id']}.jpg" if (GRIDS / f"{v['id']}.jpg").exists() else None,
                "cuts": None, "silences": None,  # 未实测，不冒充实测零切点
                "account": a["name"], "heat_score": v["score"],
            })
    # 按账号分组、组内按热度排序
    ds["videos"].sort(key=lambda v: (v.get("account", ""), -(v.get("heat_score") or 0)))
    ds["stats"]["video_count"] = len(ds["videos"])
    ds["stats"]["no_hard_cut_025"] = sum(1 for v in ds["videos"] if (v.get("cuts") or {}).get("0.25") == [])
    ds["stats"]["with_silence"] = sum(1 for v in ds["videos"] if v.get("silences"))
    ds["source"]["note"] = "多账号采集：原账号 + 检索同类账号，按粉丝/热度/点赞筛选；素材仅作节奏观察"
    DATASET.write_text(json.dumps(ds, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    c = Counter(v.get("account", "未分组") for v in ds["videos"])
    print(f"dataset.json 已更新：{len(ds['videos'])} 条")
    for k, n in c.items():
        print(f"  @{k}: {n} 条")


if __name__ == "__main__":
    main()
