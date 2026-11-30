#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Hypit 逆向模块：把原片的 hypit media probe / boundaries 与静音实测，
翻译成 Hypit 参考视频逆向产物：

    ANALYSIS   整体语义（目标 / 需保留的关系 / 需重设计的部分）
    TIMELINE   按源片时间码分段，记录对象行为服务于什么
    SCRIPT     Selections / Moments / Segments，落到合法 SVML Script
    DIRECTION  目标片的生成方向
    EXCLUDE    权利隔离清单

并产出每条一份可 `hypit check` 的 Author Source（hypit/svml/<id>.svml）。
源片只作观察证据，不进入任何生成输入。
"""
from __future__ import annotations

import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
HYPIT = EV / "hypit"
SVML_DIR = ROOT / "hypit" / "svml"

EXCLUDE = os.environ.get(
    "BENCHMARK_IP_EXCLUDE",
    "对标角色形象及其衍生形象、标志性服饰、相关字样与音效、借势标签、写实人脸、水印 Logo")


def load(vid: str) -> dict:
    p = HYPIT / f"{vid}.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def probe(v: dict) -> dict:
    return load(v["id"]).get("probe") or {}


def boundaries(v: dict, threshold: str = "0.25") -> list[float]:
    h = load(v["id"])
    cands = (h.get(f"boundaries_{threshold}") or {}).get("candidates") or []
    times = [float(c["at"]) for c in cands if isinstance(c, dict) and "at" in c]
    if times:
        return sorted(times)
    return list((v.get("cuts") or {}).get(threshold) or [])  # 兜底：ffmpeg 实测


def pick_pause(v: dict) -> dict | None:
    """选笑点前的静音段：优先 0.25–0.8s 且落在片长 45%–90% 的最后一段。"""
    dur = v.get("duration") or 12
    sil = [s for s in (v.get("silences") or []) if 0.25 <= s.get("duration", 0) <= 0.8]
    mid = [s for s in sil if dur * 0.45 <= s.get("start", 0) <= dur * 0.90]
    pool = mid or sil
    return pool[-1] if pool else None


def segments(v: dict, *, scene: str, style: str, ending: str) -> list[dict]:
    """把源片时间轴切成四段语义阶段；留白优先用实测静音，无则留设计槽位。"""
    dur = float(v.get("duration") or 12)
    p = pick_pause(v)
    open_end = min(2.0, dur * 0.18)

    if p and p.get("start", 0) > open_end + 1.2:
        rise_end = float(p["start"])
        pause_len = float(p["duration"])
        measured = True
    else:
        rise_end = dur * 0.78
        pause_len = 0.40
        measured = False
    pause_end = max(rise_end, min(rise_end + pause_len, dur - 0.5))  # 防 dur<2s 时产出负时长段
    pause_len = max(0.2, pause_end - rise_end)

    b = boundaries(v)
    cut_note = f"hypit boundaries(0.25) {len(b)} 处"
    if b:
        cut_note += "：" + " / ".join(f"{x:.2f}s" for x in b[:3])

    return [
        {"name": "定场", "start": 0.0, "end": open_end,
         "desc": f"{scene}，无片头直接入戏"},
        {"name": "递升", "start": open_end, "end": rise_end,
         "desc": f"{style}；对白误会 + 道具递换；{cut_note}"},
        {"name": "留白", "start": rise_end, "end": pause_end,
         "desc": f"笑点前静音 {pause_len:.2f}s" + ("（实测）" if measured else "（槽位值）")},
        {"name": "结算", "start": pause_end, "end": dur,
         "desc": f"{ending}，硬停在笑点上"},
    ]


def _tc(s: dict) -> str:
    return f"{s['start']:.2f}–{s['end']:.2f} {s['name']} · {s['desc']}"


def analysis_line(hook: str, style: str) -> str:
    return (f"目标：{hook}｜保留：同机位对白递升 → 笑点前留白 → 翻车硬停"
            f"｜重设计：角色 / 场景 / 段子 / 广告话术")


def direction_line(v: dict, segs: list[dict], tier: int, style: str) -> str:
    pause = segs[2]["end"] - segs[2]["start"]
    shot = "单机位近景一镜到底" if "一镜到底" in style or "不切" in style else "以长镜头近景为主"
    return (f"竖屏 9:16 · {tier}s · 30fps；真实场景 + 自有 3D 角色，主角 + 跟班，"
            f"真人只出手不露脸，全片形象一致；{shot}，靠表情与道具递升，不按秒切镜；"
            f"留白 {pause:.2f}s 后翻车硬停；广告 CTA 另起 3s 短片或后期叠字。")


def script_lines() -> list[str]:
    return [
        '<script id="joke">',
        '  <setup><lead>@{setup}【原创段子·铺垫】@{/setup}</setup>',
        '  <pause/>',
        '  <payoff><lead>@{payoff}@{beat!}【原创段子·翻车】@{/payoff}</payoff>',
        '</script>',
    ]


def prompt(v: dict, *, scene: str, style: str, hook: str, ending: str,
           tier: int, segs: list[dict] | None = None) -> str:
    """网页里可一键复制的 Hypit 逆向提示词（紧凑、可直接读）。"""
    segs = segs or segments(v, scene=scene, style=style, ending=ending)
    p = probe(v)
    spec = (f"{p.get('width', 720)}×{p.get('height', 1280)} / "
            f"{p.get('frameRate', 30)}fps" if p else "probe 缺失")
    lines = [
        f"[HYPIT 逆向] {v['id']} · {float(v.get('duration') or 0):.2f}s · probe {spec}",
        f"ANALYSIS   {analysis_line(hook, style)}",
        f"TIMELINE   {_tc(segs[0])}",
    ]
    lines += [f"           {_tc(s)}" for s in segs[1:]]
    sl = script_lines()
    lines.append(f"SCRIPT     {sl[0]}")
    lines += [f"           {x}" for x in sl[1:]]
    d = direction_line(v, segs, tier, style)
    chunks = d.split("；")
    head = "；".join(chunks[:2]) + "；"
    tail = "；".join(chunks[2:])
    lines.append(f"DIRECTION  {head}")
    if tail:
        lines.append(f"           {tail}")
    lines.append(f"EXCLUDE    {EXCLUDE}")
    return "\n".join(lines)


def svml_source(v: dict, *, scene: str, style: str, hook: str, ending: str,
                tier: int, segs: list[dict] | None = None) -> str:
    """完整 Author Source，可 `hypit check hypit/svml/<id>.svml --project hypit`。"""
    segs = segs or segments(v, scene=scene, style=style, ending=ending)
    clean = lambda s: (str(s).replace("<", "＜").replace(">", "＞").replace("&", "＆"))
    timeline = "｜".join(_tc(s) for s in segs)
    parts = [
        '<?svml using="@hypit/markup@1"?>',
        "<svml>",
        '  <import from="@hypit/script@1"/>',
        '  <import as="copy" from="@hypit/text@1"/>',
        "",
        f"  <!-- Hypit 逆向：{v['id']} · {float(v.get('duration') or 0):.2f}s · 源片仅作观察，不作生成输入 -->",
        *["  " + x for x in script_lines()],
        "",
        f"  <copy:Value id=\"analysis\">{clean(analysis_line(hook, style))}</copy:Value>",
        f"  <copy:Value id=\"timeline\">{clean(timeline)}</copy:Value>",
        f"  <copy:Value id=\"direction\">{clean(direction_line(v, segs, tier, style))}</copy:Value>",
        '  <copy:Value id="cast">自有 IP 主角 + 跟班；真人只出手不露脸；全片形象一致</copy:Value>',
        f"  <copy:Value id=\"exclude\">禁用：{clean(EXCLUDE)}</copy:Value>",
        "</svml>",
        "",
    ]
    return "\n".join(parts)


def write_svml(v: dict, source: str) -> Path:
    SVML_DIR.mkdir(parents=True, exist_ok=True)
    p = SVML_DIR / f"{v['id']}.svml"
    p.write_text(source, encoding="utf-8")
    return p
