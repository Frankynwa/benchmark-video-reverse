#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合并 0.5s 抽帧的逐条识读结果，生成唯一的视觉事实文件。

输入：<workspace>/tmpdata/half_one_<ID>.json（每条一个 agent 独立识读并即时落盘；目录可用环境变量 BENCHMARK_TMP 覆盖）
输出：references/evidence/visual_notes_half.json

生成器在 visual_notes_half.json 里查到某条的 beats 时，会优先用 0.5s
时间线事实重建提示词；查不到的条目安全回退到 1s 网格的旧识读。
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
OUT = EV / "visual_notes_half.json"
TMP = Path(os.environ.get("BENCHMARK_TMP") or (ROOT / "tmpdata"))
TMP.mkdir(parents=True, exist_ok=True)


def norm(x: dict) -> dict:
    subs = []
    for s in x.get("subtitles") or []:
        if isinstance(s, dict) and s.get("text"):
            subs.append({"t": str(s.get("t") or ""), "text": str(s["text"])})
        elif isinstance(s, str):
            subs.append({"t": "", "text": s})
    beats = []
    for b in x.get("beats") or []:
        if not isinstance(b, dict):
            continue
        lines = []
        for ln in b.get("lines") or []:
            if isinstance(ln, dict) and ln.get("text"):
                lines.append({"who": str(ln.get("who") or "画面角色"),
                              "text": str(ln["text"])})
            elif isinstance(ln, str) and ln.strip():
                lines.append({"who": "画面角色", "text": ln.strip()})
        beats.append({
            "from": str(b.get("from") or "0.0s"),
            "to": str(b.get("to") or ""),
            "action": str(b.get("action") or ""),
            "lines": lines,
            "camera": str(b.get("camera") or ""),
        })
    return {
        "id": str(x.get("id") or ""),
        "scene": str(x.get("scene") or ""),
        "roles": str(x.get("roles") or ""),
        "ip": str(x.get("ip") or ""),
        "topics": [str(t) for t in (x.get("topics") or []) if str(t).strip()],
        "props": str(x.get("props") or ""),
        "subtitles": subs,
        "beats": beats,
        "cuts": [str(c) for c in (x.get("cuts") or [])],
        "ending": str(x.get("ending") or ""),
        "hook": str(x.get("hook") or ""),
    }


def _tsec(x) -> float:
    m = re.match(r"(\d+(?:\.\d+)?)", str(x or "0"))
    return float(m.group(1)) if m else 0.0


def main() -> None:
    merged: dict[str, dict] = {}
    # 只有显式标记 "_manual": true 的人工核准条目才不被 agent 结果覆盖；
    # 未标记的旧条目允许被修正后的识读结果重写（否则改完识读重跑 merge 无效）。
    if OUT.exists():
        for x in json.loads(OUT.read_text(encoding="utf-8")):
            y = norm(x)
            if x.get("_manual"):
                y["_manual"] = True
            merged[str(x.get("id"))] = y

    found = []
    part_groups: dict[str, list] = {}
    for p in sorted(TMP.glob("half_one_*.json")):
        m = re.search(r"_p\d+\.json$", p.name)
        if m:
            base = p.name[:-len(m.group(0))]  # half_one_<ID>
            part_groups.setdefault(base, []).append(p)
            continue  # 分段文件先收组，缺完整条目时再聚合（部分数据不覆盖完整条目）
        try:
            x = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[bad] {p.name} 解析失败：{e}")
            continue
        y = norm(x)
        if not y["id"]:
            continue
        # 第一条已有人工核准版，agent 结果不覆盖。
        if y["id"] in merged and merged[y["id"]].get("_manual"):
            continue
        is_new = y["id"] not in merged
        merged[y["id"]] = y
        found.append(p)
        print(f"[ok] {p.name}: {y['id']} {'新增' if is_new else '更新'}")

    # _pN 分段聚合：按时间拼 beats/subtitles/cuts；只有该 id 缺完整条目时才补
    for base, ps in part_groups.items():
        vid = base[len("half_one_"):]
        if vid in merged:
            continue  # 完整条目优先
        parts = []
        for p in ps:
            try:
                parts.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception as e:
                print(f"[bad] {p.name} 解析失败：{e}")
        if not parts:
            continue
        parts.sort(key=lambda x: str(x.get("part", "")))
        y = norm(parts[0])
        for key in ("subtitles", "beats", "cuts"):
            y[key] = [item for x in parts for item in (x.get(key) or [])]
        y["subtitles"].sort(key=lambda s: _tsec(s.get("t")))
        y["beats"].sort(key=lambda b: _tsec(b.get("from")))
        y["cuts"] = sorted(set(y["cuts"]), key=_tsec)
        for x in parts[1:]:
            for key in ("scene", "roles", "props"):
                if not y.get(key) and x.get(key):
                    y[key] = x[key]
        y["ending"] = next((x.get("ending") for x in reversed(parts) if x.get("ending")), "")
        y["hook"] = next((x.get("hook") for x in reversed(parts) if x.get("hook")), "")
        if y["id"] in merged and merged[y["id"]].get("_manual"):
            continue
        is_new = y["id"] not in merged
        merged[y["id"]] = y
        found.append(ps[0])
        print(f"[ok] {base}_p*.json: {y['id']} {'新增' if is_new else '更新'}（{len(parts)} 段聚合）")

    if not found and not merged:
        raise SystemExit("没有任何识读结果，未改动输出")

    dataset = json.loads((EV / "dataset.json").read_text(encoding="utf-8"))
    ids = [v["id"] for v in dataset["videos"]]  # 有序：输出按 dataset 顺序（schema.md 约定）
    missing = sorted(set(ids) - set(merged))
    if missing:
        print(f"[warn] 还有 {len(missing)} 条未覆盖：{', '.join(missing[:6])}…")

    backup = OUT.with_suffix(".json.bak")
    if OUT.exists():
        shutil.copy2(OUT, backup)
    rows = [merged[i] for i in ids if i in merged]  # 保留 _manual 标记供下次合并识别
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    with_beats = sum(1 for r in rows if r["beats"])
    with_subs = sum(1 for r in rows if r["subtitles"])
    with_cuts = sum(1 for r in rows if r["cuts"])
    print(f"写入 {OUT.name}: {len(rows)} 条（有剧情分段 {with_beats} / 有字幕 {with_subs} / 有硬切 {with_cuts}）")


if __name__ == "__main__":
    main()
