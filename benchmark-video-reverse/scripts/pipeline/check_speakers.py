#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""说话主体体检：合并识读结果之后、生成提示词之前必跑。

不自动改数据——只把「可疑主体」列成清单，人工回 0.5s 网格复核。
真实踩坑：识读 agent 看到画面下方一直有只手举着手机，就把台词全标给
「拍摄者（手机持有者）」，而实际说话人是贴耳张嘴的企鹅。

用法：
    python3 server/check_speakers.py
    python3 server/check_speakers.py --strict   # 有 HARD 问题时退出码 1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
NOTES = EV / "visual_notes_half.json"

# 非人物主体：这些东西不会"张嘴说话"，出现在 who 字段就是误标。
NON_PERSON = re.compile(
    r"标语|招牌|横幅|字幕|文字|海报|广告牌|手机微信消息|微信消息|消息提示|"
    r"拟声|音效|旁白字幕|道具|包装|标签|衣服|牌子"
)
# 拍摄者/设备主体：必须人工确认这条视频里他是否真的张嘴说过话。
CAMERA_PERSON = re.compile(r"拍摄者|手机持有者|举手机|录像者|镜头持有者|举着手机")


def _norm(s: str) -> str:
    """匹配前归一：剥双语翻译段（…）/(…) 与标点，避免整串精确匹配产生假 WARN。"""
    s = re.sub(r"[（(][^）)]*[）)]", "", str(s or ""))
    return re.sub(r"[\s~！!？?。.，,、·…“”\"'：:；;—\-]", "", s)


def sec(t: str) -> float:
    m = re.match(r"([\d.]+)s", str(t or ""))
    return float(m.group(1)) if m else -1.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="发现 HARD 问题时退出码 1")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = ap.parse_args()

    if not NOTES.exists():
        raise SystemExit(f"缺少 {NOTES}")
    rows = json.loads(NOTES.read_text(encoding="utf-8"))
    issues: list[dict] = []

    for idx, x in enumerate(rows):
        vid = str(x.get("id", ""))[:12]
        beats = x.get("beats") or []
        subs = x.get("subtitles") or []
        all_lines = [ln for b in beats for ln in (b.get("lines") or [])]
        spoken = " ".join(str(ln.get("text", "")) for ln in all_lines)
        who_counts = Counter(str(ln.get("who", "")) for ln in all_lines)

        # HARD：非人物主体被当成说话人
        for b_i, b in enumerate(beats):
            for ln in b.get("lines") or []:
                who = str(ln.get("who") or "")
                if NON_PERSON.search(who):
                    issues.append({
                        "level": "HARD", "row": idx, "id": vid, "beat": b_i,
                        "who": who, "text": str(ln.get("text", "")),
                        "why": "非人物主体（文字/消息/拟声/道具）不能作为说话人；"
                               "真人对白请写角色名，屏幕文字请移到 props/scene",
                    })

        # WARN：拍摄者/设备主体，必须回帧确认是否真的张嘴
        for who, n in who_counts.items():
            if CAMERA_PERSON.search(who):
                issues.append({
                    "level": "WARN", "row": idx, "id": vid, "who": who, "count": n,
                    "why": "按动作判说话人：只有贴耳/张嘴/有明显对白姿态才算；"
                           "画面下方举手机的手通常全程不说话",
                })

        # WARN：同一条台词被标给两个以上不同主体
        by_text: dict[str, set] = {}
        for ln in all_lines:
            by_text.setdefault(str(ln.get("text", "")).strip(), set()).add(
                str(ln.get("who", ""))
            )
        for text, whos in by_text.items():
            if text and len(whos) > 1:
                issues.append({
                    "level": "WARN", "row": idx, "id": vid, "text": text,
                    "whos": sorted(whos),
                    "why": "同一句台词被标给多个主体，必然有错配",
                })

        # WARN：字幕里出现但没归给任何人的句子（漏标台词）
        # 例外：已在 props 里注明为拟声/标语的字幕，本来就不该归给说话人
        props = str(x.get("props") or "")
        spoken_n, props_n = _norm(spoken), _norm(props)
        for s in subs:
            text = str(s.get("text", "")).strip() if isinstance(s, dict) else str(s).strip()
            tn = _norm(text)
            if tn and tn not in spoken_n and tn not in props_n:
                issues.append({
                    "level": "WARN", "row": idx, "id": vid,
                    "t": str(s.get("t", "")) if isinstance(s, dict) else "",
                    "text": text,
                    "why": "字幕有这句但 lines 里没归给任何说话人",
                })

        # INFO：一条视频超过 6 个不同说话主体，容易乱标
        if len(who_counts) > 6:
            issues.append({
                "level": "INFO", "row": idx, "id": vid,
                "count": len(who_counts), "whos": list(who_counts),
                "why": "主体过多，建议连起来读一遍确认没有把同一角色写成多个名字",
            })

    hard = sum(1 for i in issues if i["level"] == "HARD")
    warn = sum(1 for i in issues if i["level"] == "WARN")
    info = sum(1 for i in issues if i["level"] == "INFO")

    if args.json:
        print(json.dumps({"total": len(issues), "hard": hard, "warn": warn,
                          "info": info, "issues": issues}, ensure_ascii=False, indent=1))
    else:
        print(f"说话主体体检：{len(rows)} 条 / HARD {hard} · WARN {warn} · INFO {info}")
        for i in issues:
            detail = " ".join(f"{k}={v}" for k, v in i.items()
                              if k not in ("level", "row", "id", "why"))
            print(f"[{i['level']:<4}] 第{i['row'] + 1}条 {i['id']} {detail}\n       {i['why']}")
        if not issues:
            print("[ok] 未发现可疑说话主体")

    if args.strict and hard:
        sys.exit(1)


if __name__ == "__main__":
    main()
