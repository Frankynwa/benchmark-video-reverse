#!/usr/bin/env python3
"""MiniMax H3 官方 API 直连（对标逆向 → 出片）（图生视频），带事前成本估算与 dry-run。

用法：
  python h3_rest.py --check                       # 只算钱，不发请求（默认就是这个）
  python h3_rest.py --send --key sk-xxx           # 真发（按签名价格立即扣费）
  python h3_rest.py --status <task_id> --key ...  # 查任务/取下载链接

设计要点：
  * 首帧用 data:image/jpeg;base64 直接塞进 content，不需要上传/资源库/Composition；
    请求体 ≤64MB，139KB 的图 base64 约 190KB，远低于上限。
  * 图生视频时 ratio 必须留空（官方文档：image-to-video 的比例由输入图决定，恒为 adaptive）。
  * 价格表是官方公开单价（每输出秒），事前可算，不依赖平台回执。
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import urllib.request
from pathlib import Path

# 官方公开单价：$ / 输出秒（platform.minimax.io/docs/pricing/overview）
PRICES = {
    ("MiniMax-H3", "2K"): 0.13,
    ("MiniMax-H3", "768P"): 0.08,
    ("MiniMax-H3", "480P"): 0.038,      # 480P 由 RunningHub 承接，按 H3 480P 计价
    ("MiniMax-H3-Highspeed", "768P"): 0.06,
    ("MiniMax-H3-Highspeed", "480P"): 0.04,
    ("MiniMax-H3-Lite", "768P"): 0.04,
    ("MiniMax-H3-Lite", "480P"): 0.025,
    ("MiniMax-H3-Max", "768P"): 0.08,
    ("MiniMax-H3-Max", "480P"): 0.05,
    ("MiniMax-H3-Max-Turbo", "768P"): 0.04,
    ("MiniMax-H3-Max-Turbo", "480P"): 0.025,
    ("MiniMax-H3-NC", "768P"): 0.03,
    ("MiniMax-H3-NC", "480P"): 0.022,
}

HOST_CN = "https://api.minimaxi.com"
HOST_IO = "https://api.minimax.io"


def estimate(model: str, resolution: str, duration: int) -> float:
    unit = PRICES.get((model, resolution.upper()))
    if unit is None:
        raise SystemExit(f"没有这个组合的公开单价：{model} / {resolution}；可选："
                         + ", ".join(f"{m}/{r}" for m, r in PRICES))
    return round(unit * duration, 4)


def load_frame(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"首帧不存在：{p}")
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def build_payload(prompt: str, frame: str | None, model: str,
                  resolution: str, duration: int, audio: bool) -> dict:
    content: list[dict] = [{"type": "text", "text": prompt}]
    if frame:
        content.append({"type": "image_url", "image_url": {"url": frame},
                        "role": "first_frame"})
    payload = {"model": model, "content": content,
               "resolution": resolution.upper(), "duration": int(duration),
               "generate_audio": bool(audio)}
    # 图生视频：比例跟随输入图（官方要求恒为 adaptive，显式传会被拒）
    if not frame:
        payload["ratio"] = "9:16"
    return payload


def post(url: str, payload: dict, key: str, timeout: int = 120) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def get(url: str, key: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {key}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-file", help="提示词文本文件（原样发送，不做任何改写）")
    ap.add_argument("--frame", help="首帧图片路径（走 base64，不需上传）")
    ap.add_argument("--model", default="MiniMax-H3-Lite")
    ap.add_argument("--resolution", default="768P")
    ap.add_argument("--duration", type=int, default=12)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--host", default=HOST_CN, choices=[HOST_CN, HOST_IO])
    ap.add_argument("--key", default=os.environ.get("MINIMAX_API_KEY"))
    ap.add_argument("--send", action="store_true", help="真的提交（会立即扣费）")
    ap.add_argument("--status", help="查询已有 task_id")
    a = ap.parse_args()

    if a.status:
        if not a.key:
            raise SystemExit("需要 --key 或环境变量 MINIMAX_API_KEY")
        print(json.dumps(get(f"{a.host}/v2/query/video_generation?task_id={a.status}", a.key),
                         ensure_ascii=False, indent=2))
        return 0

    prompt = Path(a.prompt_file).read_text(encoding="utf-8").strip() if a.prompt_file else "A calm pond."
    frame = load_frame(a.frame) if a.frame else None
    payload = build_payload(prompt, frame, a.model, a.resolution, a.duration, not a.no_audio)
    cost = estimate(a.model, a.resolution, a.duration)
    body_bytes = len(json.dumps(payload).encode("utf-8"))

    print(f"model       : {a.model}")
    print(f"resolution  : {a.resolution}")
    print(f"duration    : {a.duration}s")
    print(f"audio       : {not a.no_audio}")
    print(f"first frame : {'base64 内嵌' if frame else '无（文生）'}")
    print(f"prompt 字符 : {len(prompt)}")
    print(f"请求体大小  : {body_bytes / 1024:.1f} KB（上限 64MB）")
    print(f"**预计花费  : ${cost}**   ← 官方公开单价 × {a.duration}s")

    if not a.send:
        print("\n[dry-run] 没有发送。加 --send --key sk-xxx 才会真提交。")
        return 0
    if not a.key:
        raise SystemExit("需要 --key 或环境变量 MINIMAX_API_KEY")
    res = post(f"{a.host}/v2/video_generation", payload, a.key)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
