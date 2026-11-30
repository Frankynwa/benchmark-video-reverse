#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""识读准确度抽检对账：盲读复核 JSON vs 原识读 half_one，输出逐条差异与错误率。

用法：python3 audit_notes.py --audit tmpdata/audit_round1.json [--window 8]
复核 JSON 形如 {"readings": [{"id", "subtitles": [{t, text}], "beats": [{from, to, lines:[{who, text}]}]}]}
只对账复核覆盖的时间窗（默认 0–8s），字幕逐字比（归一化后），说话人归属单独比。
"""
import argparse, difflib, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "tmpdata"


def norm(s: str) -> str:
    """比字幕文本：先剥双语后缀括号（原识读常带英文翻译），再剥标点空白。"""
    s = re.sub(r"[（(][^）)]*[）)]", "", str(s or ""))
    s = re.sub(r"[a-zA-Z]", "", s)
    return re.sub(r"[\s~…。！？!?，,、_\-\.]", "", s)


def who_norm(w: str) -> str:
    """剥括号注释取核心名：'灰衣女（广播室女老师）' → '灰衣女'；含'看不清'单列。"""
    return re.sub(r"（[^）]*）", "", str(w or "")).strip()


def who_match(a_raw: str, a_core: str, b: str) -> bool:
    """别名容差：核心名相等，或一方全名出现在另一方（含括号别名）里。"""
    a_raw, b = str(a_raw or ""), str(b or "")
    return bool(a_core) and (a_core == b or a_core in b or b in a_raw or b in a_core)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", required=True)
    ap.add_argument("--window", type=float, default=8.0)
    a = ap.parse_args()
    data = json.loads(Path(a.audit).read_text(encoding="utf-8"))
    tot_sub = hit_sub = tot_who = hit_who = 0
    diffs = []
    for r in data.get("readings", []):
        vid = r["id"]
        ref = None
        for cand in (TMP / f"half_one_{vid}.json",):
            if cand.exists():
                ref = json.loads(cand.read_text(encoding="utf-8"))
        if not ref:
            diffs.append(f"[{vid}] 缺原识读文件，跳过")
            continue
        # 字幕对账（只比窗口内）
        ref_subs = [s for s in (ref.get("subtitles") or [])
                    if _t(s.get("t")) < a.window]
        for s in r.get("subtitles", []):
            if _t(s.get("t")) >= a.window:
                continue
            tot_sub += 1
            ns = norm(s["text"])
            best, ratio = None, 0.0
            for rs in ref_subs:
                q = difflib.SequenceMatcher(None, ns, norm(rs["text"])).ratio()
                if q > ratio:
                    best, ratio = rs, q
            if ratio >= 0.85:
                hit_sub += 1
            else:
                diffs.append(f"[{vid}] 字幕不一致 t={s['t']} 复核「{s['text']}」 vs 原「{best['text'] if best else '—'}」({ratio:.2f})")
        # 说话人对账（按台词文本对齐）
        ref_lines = [(who_norm(l.get("who")), l.get("text", ""))
                     for b in (ref.get("beats") or []) for l in (b.get("lines") or [])
                     if _t(b.get("from")) < a.window]
        for b in r.get("beats") or []:
            for l in b.get("lines") or []:
                tot_who += 1
                w = who_norm(l.get("who"))
                match = next((rw for rw, tx in ref_lines
                              if difflib.SequenceMatcher(None, norm(l.get("text")), norm(tx)).ratio() >= 0.85), None)
                if "看不清" in str(l.get("who")):
                    diffs.append(f"[{vid}] 复核存疑 t={b.get('from')}「{l.get('text')}」原标「{match or '?'}」（复核见闭嘴/未见张嘴）")
                elif match and who_match(l.get("who"), w, match):
                    hit_who += 1
                else:
                    diffs.append(f"[{vid}] 归属不一致 t={b.get('from')}「{l.get('text')}」复核「{w}」 vs 原「{match or '?'}」")
    print("\n".join(diffs) or "无差异")
    print(f"\n=== 对账：字幕 {hit_sub}/{tot_sub} 一致（{hit_sub / max(tot_sub, 1):.0%}）；说话人归属 {hit_who}/{tot_who} 一致（{hit_who / max(tot_who, 1):.0%}）")


def _t(x) -> float:
    m = re.match(r"(\d+(?:\.\d+)?)", str(x or "0"))
    return float(m.group(1)) if m else 0.0


if __name__ == "__main__":
    main()
