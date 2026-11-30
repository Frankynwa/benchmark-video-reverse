#!/usr/bin/env python3
"""用 Hypit 官方 media 命令对全部对标原片做逆向实测。

产出 references/evidence/hypit/<id>.json：probe（时长/尺寸/帧率/音轨）
+ boundaries（两档阈值的机械变化候选，非剪辑判定）。
"""
from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
CLIPS = EV / "clips"
OUT = EV / "hypit"
OUT.mkdir(parents=True, exist_ok=True)


def run(args: list[str]) -> dict:
    p = subprocess.run(["hypit", *args], capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        return {"error": (p.stderr or p.stdout).strip()[:300]}
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"raw": p.stdout.strip()[:500]}


def one(path: Path) -> str:
    vid = path.stem
    dest = OUT / f"{vid}.json"
    if dest.exists():
        try:
            old = json.loads(dest.read_text(encoding="utf-8"))
            if not any(isinstance(v, dict) and v.get("error") for v in old.values()):
                return f"{vid} cached"  # 失败记录不缓存，下次重试
        except Exception:
            pass
    rec: dict = {"id": vid}
    rec["probe"] = run(["media", "probe", str(path), "--json"])
    for th in ("0.25", "0.15", "0.08"):
        rec[f"boundaries_{th}"] = run(
            ["media", "boundaries", str(path), "--json", "--rate", "2", "--threshold", th]
        )
    dest.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    b = rec.get("boundaries_0.25") or {}
    return f"{vid} probe={rec['probe'].get('duration')}s cuts@.25={len(b.get('candidates') or [])}"


def main() -> None:
    clips = sorted(CLIPS.glob("*.mp4"))
    print(f"hypit media 逆向：{len(clips)} 条", flush=True)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, line in enumerate(ex.map(one, clips), 1):
            print(f"[{i:2d}/{len(clips)}] {line}", flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
