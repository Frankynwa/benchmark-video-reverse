#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
后端分析模块：把 Hypit 逐帧实测数据翻译成「逆向提示词 + 爆点拆解」
================================================================
所有结论都带 evidence 标记：
  measured  = hypit media probe / boundaries + 静音检测的客观量测
  observed  = 来自逐秒网格图的人工识读（仅部分样本）
  derived   = 由标题语义 + 实测结构规则推导
  designed  = 为复用而设计，不是实测值
  mechanism = 平台通行机制解释，非因果证明

提示词由 seedance_prompt 生成：按 @hypit/seedance-kits/speaker-v1 的
BASE / 轴 / 槽位结构，组装成一段完整、可直接复制的 Seedance 2.0 提示词。
hypit_reverse 仍产出可 hypit check 的 .svml 存档，但不作为主展示。
前端只渲染这些字段，不自行推断。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import hypit_reverse as hr
import seedance_prompt as sp

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
DATASET = EV / "dataset.json"
ANALYSIS = EV / "analysis.json"

# 逐秒网格图人工识读结果（有则填，没有则留空并在网页标注「未人工识读」）
# 角色设定经 5 条高播放样本人工识读校正：两个固定 Q 版 3D 娃娃
#   ① 企鹅连体装 + 黑发 + 金链（主导 / 耍赖方）② 绿色恐龙头套装（跟班 / 吃瓜方）
# 真人仅手部出镜（递手机、指瓶盖），不露脸 —— 这一点直接决定自有 IP 的三角关系设计。
DEFAULT_ROLES = "识读数据不足：角色设定以识读记录为准（勿套用任何示例剧人设）"

VISUAL_NOTES: dict[str, dict] = {
    "7705621838088372258": {
        "content": "便利店冷柜前，两个 3D 娃娃拿瓶盖兑饮料，被一句「这个没中奖」敷衍后，结尾搬出一整柜瓶盖反将一军",
        "scene": "便利店 / 超市冷饮冰柜前，真实货架实拍 + 3D 角色合成",
        "roles": DEFAULT_ROLES,
        "acting": "近景一镜到底；表情从皱眉到张嘴递升；道具为瓶盖与冰柜饮料，结尾切出一整柜瓶盖",
        "subtitle": "全程内嵌对白字幕（「老妹我不认识字」「你看一下中奖没有」「这个没中奖」…）",
        "ending": "用一堆瓶盖反将一军，占便宜方翻车",
    },
    "7707118000469442610": {
        "content": "中式餐厅里，俩娃娃吃完饭宣称「本大爷吃饭从来不结账」，真人举手机叫人，结尾当场被反制",
        "scene": "中式餐厅大堂，真实食客与桌椅实拍 + 3D 角色合成",
        "roles": DEFAULT_ROLES,
        "acting": "开场背影转身，中段近景对白与夸张表情（皱眉 / 张嘴），结尾切餐厅全景；真人手举手机出镜",
        "subtitle": "全程内嵌对白字幕（「本大爷吃饭从来不结账」「你新来的吧」「现在知道我是谁了吧」…）",
        "ending": "耍赖不结账被真人用手机反制，硬停在笑点上",
    },
    "7709033187111862306": {
        "content": "火车站快餐柜台，为「想吃快餐」一路耍赖递道具，近景一镜到底，结尾自己吃瘪",
        "scene": "火车站候车 / 快餐柜台，真实街景实拍 + 3D 角色合成",
        "roles": DEFAULT_ROLES,
        "acting": "表情夸张递升，道具（快餐 / 饮料）逐次递换，近景一镜到底约 12s",
        "subtitle": "全程内嵌对白字幕",
        "ending": "捣蛋方自食其果，硬停在笑点上",
    },
    "7710208459689771048": {
        "content": "人行道摆摊卖冰镇西瓜汁，多景别跳切加爆炸特效，摊位越闹越乱最后翻车",
        "scene": "街边人行道 / 冰镇西瓜汁摊位，真实街景实拍 + 3D 角色合成",
        "roles": DEFAULT_ROLES,
        "acting": "多景别跳切 + 爆炸特效，表情夸张",
        "subtitle": "全程内嵌对白字幕",
        "ending": "摊位翻车收尾",
    },
    "7709447455971999807": {
        "content": "店铺门口全程零切镜，靠对白误会和道具递换把一件小事闹大，结尾自食其果",
        "scene": "日常街景 / 店铺门口，真实街景实拍 + 3D 角色合成",
        "roles": DEFAULT_ROLES,
        "acting": "全程零切换一镜到底，靠对白误会和道具递换推进",
        "subtitle": "全程内嵌对白字幕",
        "ending": "捣蛋方自食其果",
    },
}

SCENE_RULES: list[tuple[str, str]] = [
    (r"瓶盖|饮料|中奖|可乐", "便利店 / 冷饮冰柜前"),
    (r"不结账|结账|偷手机|饭店|吃饭|餐厅", "餐厅大堂 / 结算台"),
    (r"火车站|车站|高铁", "车站候车 / 快餐柜台"),
    (r"人行道|路边|街边", "街边人行道 / 临时摊位"),
    (r"看病|医院|医生", "诊室 / 看病窗口"),
    (r"西瓜|冰镇|果汁", "街边冷饮摊"),
    (r"汉堡|快餐|吃", "快餐柜台"),
    (r"存钱|银行|工资|薪资", "银行柜台 / 结算窗口"),
    (r"砍价|买|卖|店|便宜", "小店铺 / 议价现场"),
    (r"开锁|锁|门", "门口 / 锁具特写"),
    (r"搬出去|离开|独立|长大|家", "家门口 / 生活空间"),
    (r"巧克力|腹肌|健身", "日常起居 / 身体梗"),
]

HOOK_RULES: list[tuple[str, str, str]] = [
    (r"没想到|本想|占便宜|结果|瓶盖|换|耍我|耍|糊弄|不结账|赖账|偷|没点|白嫖|免费", "占便宜翻车", "预期违背：观众以为要占便宜，结尾反向结算"),
    (r"不想我|拉着我|离开|挽留", "撒赖式情感错位", "把日常离别夸张成肢体拉扯，零成本代入"),
    (r"重新定义|八百个心眼|心眼", "概念偷换", "一本正经地给日常词重新下定义，制造语义落差"),
    (r"长大|独立|搬出去", "人设反差", "幼态形象宣称独立，反差自带笑点"),
    (r"是出了名的快|神操作|出名", "能力夸张", "把普通动作吹成超能力，反差在收尾露馅"),
]


def guess_scene(title: str) -> str:
    for pat, label in SCENE_RULES:
        if re.search(pat, title):
            return label
    return "日常街景"


def guess_hook(title: str) -> tuple[str, str]:
    for pat, name, reason in HOOK_RULES:
        if re.search(pat, title):
            return name, reason
    return "日常场景荒诞化", "把零门槛生活场景塞进不合常理的举动，理解成本≈0"


def cut_style(v: dict) -> tuple[str, str]:
    raw = v.get("cuts")
    if not isinstance(raw, dict) or raw.get("0.25") is None:
        return "未实测 · 切点未知", "该条未做（或未完成）逐帧实测，切点未知，不能按零硬切解读"
    cuts = raw.get("0.25") or []
    n = len(cuts)
    if n == 0:
        return "零硬切 · 一镜到底", "0.25 阈值未检出硬切，画面变化靠表情、道具递换与对白推进"
    if n <= 2:
        return "少量切换 · 近景主导", f"0.25 阈值检出 {n} 个切点，主体仍是长镜头近景"
    return "多景别跳切", f"0.25 阈值检出 {n} 个切点，靠景别跳切与特效加压"


def silence_desc(v: dict) -> str:
    if v.get("silences") is None:
        return "未实测（静音段未知）"
    ss = [s for s in (v.get("silences") or []) if 0.25 <= s["duration"] <= 1.2]
    if not ss:
        return "未检出 0.25s 以上静音段"
    s = ss[0]
    return f"{s['start']:.2f}–{s['end']:.2f}s 有 {s['duration']:.2f}s 静音留白（通常卡在笑点前）"


MAIN_TIERS = (10.1, 12.1, 15.1)


def nearest_tier(dur: float) -> int:
    return min((10, 12, 15), key=lambda t: abs(t - dur))


def hypit_observe(v: dict, *, scene: str, style: str, hook: str, ending: str) -> str:
    """Hypit 参考视频逆向记录：ANALYSIS + 时间码级 TIMELINE（源片只作观察）。"""
    segs = hr.segments(v, scene=scene, style=style, ending=ending)
    lines = [
        f"[Hypit 逆向观察] {v['id']} · {v.get('duration')}s · 源片仅作观察，不作生成输入",
        f"ANALYSIS  {hr.analysis_line(hook, style)}",
        "TIMELINE（源片时间码）",
    ]
    lines += [f"  {s['start']:.2f}–{s['end']:.2f} {s['name']} · {s['desc']}" for s in segs]
    lines += [
        f"规格  probe={hr.probe(v)}",
        f"边界  hypit boundaries(0.25)={hr.boundaries(v)}",
        f"画面  {(VISUAL_NOTES.get(v['id']) or {}).get('content') or content_line(v, scene, hook)}",
        "版权  含第三方形象与借势标签，不得复制进自有内容",
    ]
    return "\n".join(lines)


def best_scene(v: dict) -> str:
    vis = VISUAL_NOTES.get(v["id"]) or {}
    return (vis.get("scene") or guess_scene(v.get("clean_title") or v.get("title") or "")).split("，")[0]


def reverse_safe(v: dict, *, scene: str, style: str, hook: str, ending: str, tier: int) -> str:
    """自有 IP 改写：直接复用 Hypit 逆向提示词。"""
    return hr.prompt(v, scene=scene, style=style, hook=hook, ending=ending, tier=tier)


# ---------- 精简交付字段：网页只展示内容 / 爆点 / 提示词 / 改编方向 ----------
ENDINGS = {
    "占便宜翻车": "占便宜没成，反被反将一军",
    "撒赖式情感错位": "撒赖被一句话拆穿",
    "概念偷换": "一本正经的歪理被当场戳破",
    "人设反差": "装大人当场露馅",
    "能力夸张": "吹出去的本事当场露馅",
    "日常场景荒诞化": "荒唐举动翻车收尾",
}
HOOK_SHORT = {
    "占便宜翻车": "以为能白嫖，结尾反向结算",
    "撒赖式情感错位": "把日常离别演成肢体拉扯",
    "概念偷换": "一本正经给日常词重新下定义",
    "人设反差": "幼态形象偏偏装大人",
    "能力夸张": "普通动作吹成超能力后露馅",
    "日常场景荒诞化": "零门槛场景里塞进不合常理的举动",
}


def real_hook(v: dict) -> str:
    """0.5s 抽帧识读得到的真实笑点；没有则回退到标题推断。"""
    hn = sp.half_notes().get(v["id"])
    if hn and hn.get("hook"):
        return str(hn["hook"]).strip()
    return ""


def content_line(v: dict, scene: str, hook: str) -> str:
    rh = real_hook(v)
    if rh:
        return rh if rh.endswith(("。", "！", "？")) else rh + "。"
    vis = VISUAL_NOTES.get(v["id"]) or {}
    if vis.get("content"):
        s = vis["content"]
        return s if s.endswith("。") else s + "。"
    t = (v.get("clean_title") or v.get("title") or "").strip()  # 不再按示例角色名剥前缀
    t = re.split(r"[，,、]", t)[0][:22]
    line = f"{scene}：{t}，{ENDINGS.get(hook, '翻车收尾')}"
    return line if line.endswith("。") else line + "。"


def measure_line(v: dict, hn: dict | None = None) -> str:
    """【实测量测】行：未采集的统计写「未实测」，绝不印成 0（伪实测）。

    dataset 里 cuts / silences 为 null 表示该条没跑过 ffmpeg 实测（手动片源、
    只补了 title/duration 的条目）。旧实现直接 len([]) 得出「硬切 0 处、
    静音 0 段」，把「没测」冒充成「测了是 0」。

    AI 生成片段的帧间差异低于 0.25 场景阈值，ffmpeg 会漏掉真实硬切，
    而 0.5s 逐格识读能看见——两者不一致时并列写出，以逐格为准，
    绝不能在同一份文档里一边说「硬切 0 处」一边列出 4 个切点。
    """
    if hn is None:
        hn = sp.half_notes().get(v.get("id")) or {}
    cuts_raw = v.get("cuts")
    cuts = cuts_raw.get("0.25") if isinstance(cuts_raw, dict) else None
    sil = v.get("silences")
    views = f"{v['view_count']} 播放" if v.get("view_count") is not None else "播放未采集"
    likes = f"{v['like_count']} 赞" if v.get("like_count") is not None else "赞未采集"
    cmts = f"{v['comment_count']} 评" if v.get("comment_count") is not None else "评未采集"
    note_cuts = hn.get("cuts") or []
    if cuts is None:
        cut_txt = "0.25 场景阈值未实测"
    elif note_cuts and len(note_cuts) > len(cuts):
        cut_txt = (f"0.25 场景阈值实测 {len(cuts)} 处、0.5s 逐格识读 {len(note_cuts)} 处切镜"
                   "（AI 生成帧间差异小，场景阈值会漏检，以逐格为准）")
    else:
        cut_txt = f"0.25 阈值硬切 {len(cuts)} 处"
    sil_txt = f"0.25s 以上静音 {len(sil)} 段" if sil is not None else "0.25s 以上静音未实测"
    return (f"【实测量测】{float(v.get('duration') or 0):.2f}s · {views} · {likes} · {cmts}；"
            f"{cut_txt}，{sil_txt}。")


def content_detail(v: dict, scene: str, hook: str) -> str:
    """逐秒网格图识读 + 实测量测 → 分模块的内容详解（不给推理链）。"""
    hn = sp.half_notes().get(v["id"])
    cuts = (v.get("cuts") or {}).get("0.25") or []
    sil = v.get("silences") or []
    if hn and hn.get("beats"):
        beats = " → ".join(
            f"{b.get('from','')}–{b.get('to','')} {b.get('action','')}" for b in hn["beats"])
        subs = " → ".join(f"{x.get('t','')}「{x.get('text','')}」" for x in hn.get("subtitles") or [])
        lens = "、".join(hn.get("cuts") or [])
        ip_pub = []
        if (hn.get("ip") or "").strip():
            ip_pub.append(f"【角色 IP】{hn['ip'].strip().rstrip('。')}。")
        if hn.get("topics"):
            ip_pub.append("【发布话题】" + " ".join(
                t if str(t).startswith("#") else f"#{t}" for t in hn["topics"]) + "。")
        return "\n".join([
            f"【场景与角色】{hn.get('scene','')}；{hn.get('roles','')}；"
            f"可见道具：{hn.get('props','')}。",
            *ip_pub,
            f"【剧情推进】{beats}。",
            f"【字幕对白】{subs}。" if subs else "【字幕对白】画面有内嵌中文字幕，逐格读不清。",
            f"【镜头与收尾】{'固定机位，' + lens + ' 硬切' if lens else '固定机位一镜到底'}；"
            f"钩子：{hn.get('hook','')}；{hn.get('ending','')}。",
            measure_line(v),
        ])
    n = sp.notes().get(v["id"], {})
    sub = n.get("subtitle") or ""
    lines = [
        f"【场景与角色】{n.get('scene') or scene}；{n.get('roles') or DEFAULT_ROLES}；"
        f"可见道具：{n.get('props') or '与场景相称的日常道具'}。",
        f"【剧情推进】{(n.get('action') or '两人对白起手').replace('→', ' → ')}。",
    ]
    if sub and not any(k in sub for k in ("看不清", "不确定", "疑似", "似有")):
        lines.append(f"【字幕对白】{sub.replace('／', ' / ')}。")
    lines += [
        f"【镜头与收尾】{n.get('shot') or '固定机位近景'}；"
        f"{n.get('expression') or '夸张'}表情；"
        f"{n.get('ending') or ENDINGS.get(hook, '翻车收尾')}。",
        measure_line(v),
    ]
    return "\n".join(lines)


def prompt_short(v: dict, style: str, hook: str, scene: str) -> str:
    """Hypit 逆向提示词：ANALYSIS / TIMELINE / Script / DIRECTION / EXCLUDE。"""
    return hr.prompt(v, scene=scene, style=style, hook=hook,
                     ending=ENDINGS.get(hook, "翻车收尾"), tier=nearest_tier(v.get("duration") or 12))


def direction_short(v: dict, scene: str, hook: str) -> list[str]:
    return [
        f"Script 重写段子（保留 @{{setup}} → @{{beat!}} → @{{payoff}}），场景换自有场景库",
        "角色整体换自有 IP 双角色，真人仍只出手；镜头结构不改",
        f"锁 {nearest_tier(v.get('duration') or 12)}s，CTA 另起短片，每批只换一个变量",
    ]


def hook_analysis(v: dict, style: str) -> dict:
    title = v.get("clean_title") or v.get("title") or ""
    name0, reason0 = guess_hook(title)
    dur = v.get("duration") or 0
    cuts = (v.get("cuts") or {}).get("0.25") or []
    vis = bool(VISUAL_NOTES.get(v["id"]))
    sil = silence_desc(v)
    hn = sp.half_notes().get(v["id"])
    rh = real_hook(v)
    # 有 0.5s 真实剧情时，爆点类型 / 机制全部改用实际反转，不再用标题猜。
    name = rh or name0
    reason = (f"逐格 0.5s 实测：{rh}" if rh else reason0)
    feature = (
        f"{dur:.2f}s；{style}；{name}；"
        f"{'笑点前有静音留白' if not sil.startswith('未检出') else '无明显留白'}；"
        f"播放 {v.get('view_count') or 0}、赞 {v.get('like_count') or 0}、评 {v.get('comment_count') or 0}"
    )
    why = [
        reason,
        f"{dur:.1f}s 落在 10–15s 极短区间 → 完播门槛极低，平台易于给推荐权重（机制解释，非因果证明）",
        "无片头直接进冲突 + 二元关系 → 零理解成本，划走成本高于看完（机制解释）",
        ("不靠剪辑靠表演递升 → 竖屏小屏上也读得懂，适合静音/弱网刷播（结构推断）"
         if not cuts else "景别跳切加压 → 短时内连续投放小剂量刺激（结构推断）"),
    ]
    direction = [
        f"按 TIMELINE 四段关系锁 {nearest_tier(dur)}s（原片 {dur:.2f}s）",
        f"保留「{name}」这一层机制，场景换成自有场景库：{best_scene(v)}",
        "Script 用 @{setup} / @{beat!} / @{payoff} 锚住笑点，段子与话术全部原创",
        "自有 IP 双角色 + 真人只出手，全片形象一致",
        "同一模板只换一个变量（段子 / 场景 / CTA），做 A/B",
    ]
    return {
        "type": name,
        "feature": feature,
        "why": why,
        "direction": direction,
        "confidence": "高（0.5s 逐格实测 + 结构实测）+ 机制解释（未验证因果）",
        "visual_read": vis,
        "evidence": {"时长/切点/静音/播放": "measured",
                     "画面/角色/字幕/剧情": "observed（0.5s 逐格识读）" if hn else "derived",
                     "爆点类型": "observed（逐格真实反转）" if rh else "derived（标题语义）",
                     "为什么会爆": "mechanism"},
    }


def mechanisms(dataset: dict) -> list[dict]:
    s = dataset.get("stats", {})
    vs = dataset.get("videos", [])
    # 统计一律从 videos 现算，不依赖 stats 镜像（镜像可能缺失/过期）
    n = len(vs)
    no_cut = sum(1 for v in vs if isinstance(v.get("cuts"), dict) and (v["cuts"] or {}).get("0.25") == [])
    with_sil = sum(1 for v in vs if v.get("silences"))
    durs = [float(v["duration"]) for v in vs if v.get("duration")]
    mean = round(sum(durs) / len(durs), 2) if durs else None
    main = sum(1 for v in vs if v.get("duration") and round(v["duration"], 1) in MAIN_TIERS)
    odd = [f"{float(v['duration']):.1f}s" for v in vs
           if v.get("duration") and round(v["duration"], 1) not in MAIN_TIERS]
    outliers = n - main
    best_sil = max((x for v in vs for x in (v.get("silences") or [])),
                   key=lambda x: x.get("duration") or 0, default=None)
    max_cuts = max((len((v.get("cuts") or {}).get("0.25") or []) for v in vs), default=0)
    # ↓ 以下机制特征全部从识读数据现算，不再携带任何示例研究样本的写死结论
    hn_all = sp.half_notes()
    role_count: dict[str, int] = {}
    for v in vs:
        hn = hn_all.get(str(v.get("id"))) or {}
        for r in re.split(r"[；;、/]|（[^）]*）", hn.get("roles") or ""):
            r = r.strip(" ，,。（）:：")
            if 1 < len(r) <= 10:
                role_count[r] = role_count.get(r, 0) + 1
    cast = sorted((r for r, c in role_count.items() if c >= 2), key=lambda r: -role_count[r])[:6]
    scenes: list[str] = []
    for v in vs:
        hn = hn_all.get(str(v.get("id"))) or {}
        sc = (hn.get("scene") or "").split("；")[0].split("：")[0].strip()[:14]
        if sc and sc not in scenes:
            scenes.append(sc)
    pats = {"悬念结果体": r"结果|没想到|居然|竟然", "本想/以为体": r"本想|以为",
            "重新定义/挑战体": r"重新定义|挑战|教你"}
    title_hits = {k: sum(1 for v in vs if re.search(p, str(v.get("clean_title") or v.get("title") or "")))
                  for k, p in pats.items()}
    dates = sorted(str(v.get("release_date") or "") for v in vs if v.get("release_date"))
    span = f"{dates[0]} 至 {dates[-1]}" if len(dates) >= 2 else ""
    tags: list[str] = []
    for v in vs:
        for t in re.findall(r"#(\S+)", str(v.get("title") or "")):
            if t not in tags:
                tags.append(t)
    return [
        {"name": "模板化固定时长", "feature": f"{main}/{n} 条落在 10.1 / 12.1 / 15.1 三档，均值 {mean}s"
         + (f"；另有 {outliers} 条离群：{'、'.join(odd)}" if odd else ""),
         "why": "完播率门槛极低，算法易给推荐权重；同一时长模板让量产与 A/B 成本趋近于零",
         "direction": "锁 10/12/15s 三档，超了砍段子不砍节拍；离群值不追", "level": "measured"},
        {"name": "不靠剪辑靠表演", "feature": f"0.25 阈值下 {no_cut}/{n} 条零硬切，其余最多 {max_cuts} 个切点；画面变化靠表情、道具递换、台词误会",
         "why": "竖屏小屏 + 静音刷播环境下，长镜头近景比跳切更易读；也规避多镜头形象崩坏",
         "direction": "Script / DIRECTION 写「一镜到底」，禁用按秒强制切镜", "level": "measured"},
        {"name": "笑点前留白", "feature": f"{with_sil}/{n} 条检出 0.25s 以上静音段"
         + (f"；最长静音 {best_sil['duration']}s（{best_sil['start']}–{best_sil['end']}s）" if best_sil else ""),
         "why": "声音突然抽空制造预期悬停，把注意力压到下一帧的翻车上",
         "direction": "TIMELINE 留白段固定 0.3–0.6s，笑点后硬停", "level": "measured"},
        {"name": "固定阵容可追更", "feature": (f"跨条目复现角色：{'、'.join(cast)}（识读 roles 现算）" if cast
         else "识读数据不足，未识别固定班底"),
         "why": "固定班底让人设可追更、对白有接梗对象",
         "direction": "自有 IP 固定班底，配色与识别特征全片固定",
         "level": "observed" if cast else "derived"},
        {"name": "低门槛真实场景", "feature": (f"本批场景：{'、'.join(scenes[:5])}（识读 scene 现算）" if scenes
         else "识读数据不足"),
         "why": "理解成本≈0，场景本身自带生活代入",
         "direction": "建自有场景库，道具≤3 件、配色≤3", "level": "observed" if scenes else "derived"},
        {"name": "标题钩子结构", "feature": "；".join(f"{k} {c}/{n} 条" for k, c in title_hits.items()) + "（标题现算）",
         "why": "预期违背连续投放；一期只换一个变量即可复用整条结构",
         "direction": "段子必须原创重写，只借结构不借台词", "level": "derived"},
        {"name": "系列化量产 + 话题标签", "feature": (f"发布跨度 {span}，共 {n} 条；话题标签：{'、'.join(tags[:6]) or '无'}（现算）"),
         "why": "算法认标签、用户追更、单条试错成本≈0",
         "direction": "一份模板 × N 段子；标签改自有话题（借势 IP 标签见红线区）", "level": "derived"},
    ]


def build(dataset: dict, *, write_svml: bool = True) -> dict:
    videos = []
    for v in dataset.get("videos", []):
        style, style_why = cut_style(v)
        scene = best_scene(v)
        hook, reason = guess_hook(v.get("clean_title") or v.get("title") or "")
        ending = ENDINGS.get(hook, "翻车收尾")
        tier = nearest_tier(v.get("duration") or 12)
        segs = hr.segments(v, scene=scene, style=style, ending=ending)
        p = sp.build(v)
        p2 = sp.build_strict(v)
        src = hr.svml_source(v, scene=scene, style=style, hook=hook, ending=ending, tier=tier, segs=segs)
        if write_svml:
            hr.write_svml(v, src)
        videos.append({
            "id": v["id"],
            "account": v.get("account", ""),
            "heat_score": v.get("heat_score"),
            "view_count": v.get("view_count"),
            "like_count": v.get("like_count"),
            "style": style,
            "style_why": style_why,
            "scene": scene,
            "content": content_line(v, scene, hook),
            "content_detail": content_detail(v, scene, hook),
            "hook_short": real_hook(v) or f"{hook} · {HOOK_SHORT.get(hook, '反差收尾')}",
            "prompt_short": p,
            "seedance_prompt": p,
            "seedance_prompt_strict": p2,
            "prompt_svml": src,
            "hypit_timeline": segs,
            "hypit_probe": hr.probe(v),
            "hypit_boundaries": hr.boundaries(v),
            "direction_short": direction_short(v, scene, hook),
            "visual": VISUAL_NOTES.get(v["id"]),
            "reverse_observe": hypit_observe(v, scene=scene, style=style, hook=hook, ending=ending),
            "reverse_safe": p,
            "hook": hook_analysis(v, style),
        })
    return {
        "generated_at": dataset.get("generated_at"),
        "mechanisms": mechanisms(dataset),
        "videos": videos,
        "redlines": [
            "对标视频仅作观察证据，不进任何生成输入（图生视频 / 参考视频 / 首尾帧一律不用）",
            "不复制对标形象：识读记录中的角色造型、标志性服饰及其衍生形象",
            "不复制名称与叫声：对标角色名、标志性叫声、音效与专属口头禅",
            "不复制台词、字幕文案、段子原文与标题句式",
            "不挂借势话题标签（游戏 IP 相关话题一律换成自有话题）",
            "用于广告投放等商业用途，须按商业使用标准做权利隔离",
            "据公开报道该形象已有权利方登记，本文不核验登记原文，结论按最保守处理",
        ],
        "levels": [
            ["measured", "客观量测", "hypit media probe / boundaries + 静音检测 + 元数据", "可直接引用"],
            ["observed", "人工识读", "逐秒网格图，仅 5 条已人工看过", "仅这 5 条可引用画面细节"],
            ["derived", "规则推导", "标题语义 + 实测结构映射", "标注为推断，需复核"],
            ["designed", "复用设计", "ANALYSIS / TIMELINE / Script 的 Selections 与 Moments", "论好不好用，不论真假"],
            ["mechanism", "机制解释", "平台通行逻辑", "解释不是证明，需投放 A/B 验证"],
        ],
    }


def build_markdown(dataset: dict, result: dict | None = None, *, write_svml: bool = True) -> str:
    """精简交付：一张表 + 2.0 投喂版 + 完整逆向档案，不写来源与推理链。"""
    result = result or build(dataset, write_svml=write_svml)
    by_id = {a["id"]: a for a in result["videos"]}
    clean = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    # 表头合计必须现算：dataset["stats"]["total_views"] 是采集期快照，手动片源/补数据后恒为 0
    _views = [v["view_count"] for v in dataset["videos"] if v.get("view_count") is not None]
    if _views:
        head = (f"{len(dataset['videos'])} 条 · 合计 {sum(_views) / 10000:.1f} 万播放"
                + ("" if len(_views) == len(dataset["videos"]) else f"（{len(_views)}/{len(dataset['videos'])} 条有播放数据）")
                + " · ")
    else:
        head = f"{len(dataset['videos'])} 条 · 播放量未采集 · "
    lines = [
        "# 对标原视频 · Seedance 2.0 投喂版 + 完整逆向档案", "",
        head + "两版提示词：投喂版可直接粘贴，档案版供人读与二次改编", "",
        "| # | 视频 | 时长 | 播放 | 内容 | 爆点 |",
        "|---|---|---|---|---|---|",
    ]
    for i, v in enumerate(dataset["videos"], 1):
        a = by_id.get(v["id"], {})
        play = v.get("view_count")
        lines.append(
            f"| {i:02d} | {clean(v.get('clean_title') or v.get('title') or '')} | {(v.get('duration') or 0):.1f}s | "
            f"{play if play is not None else '未采集'} | "
            f"{clean(a.get('content',''))} | {clean(a.get('hook_short',''))} |"
        )
    lines += ["", "## 一、Seedance 2.0 投喂版（官方方言 · 无时间戳 · 可直接粘贴）", ""]
    for i, v in enumerate(dataset["videos"], 1):
        a = by_id.get(v["id"], {})
        secs = min(15, max(4, int(round(v.get("duration") or 12))))
        lines += [f"### {i:02d} {v.get('clean_title') or v.get('title') or ''}", "",
                  f"> 界面参数：{secs}s · 9:16 · 720p（不要写进提示词正文）", ""]
        detail = a.get("content_detail", "")
        if detail:
            lines += [detail.replace("\n", "  \n"), ""]
        lines += ["```text", a.get("seedance_prompt_strict", ""), "```", ""]
    lines += ["", "## 二、完整逆向档案（Hypit kits 块结构 · 供人读与二次改编）", ""]
    for i, v in enumerate(dataset["videos"], 1):
        a = by_id.get(v["id"], {})
        lines += [f"### {i:02d} {v.get('clean_title') or v.get('title') or ''}", "",
                  "```text", a.get("seedance_prompt", ""), "```", ""]
    lines += ["---", "",
              "投喂版按 Seedance 2.0 官方方言组装（@图片1 首帧绑定、镜头序号、"
              "{角色用中文说：“逐字台词”}、<声音>、（音乐）、【字幕】，不按建议字数压缩）；"
              "完整档案版按 @hypit/seedance-kits 的块结构组装（BASE / COMPOSITION / CAMERA / "
              "EDIT RHYTHM / PERFORMANCE / GESTURE / TIMELINE / DIALOGUE / AUDIO / HYGIENE）。"
              "仅作原片内容复刻参考，商业使用请替换形象、台词与标签。", ""]
    return "\n".join(lines)


def main() -> None:
    d = json.loads(DATASET.read_text(encoding="utf-8"))
    a = build(d)
    ANALYSIS.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "对标拆解与视频提示词.md").write_text(build_markdown(d, a), encoding="utf-8")
    print(f"analysis.json: {len(a['videos'])} 条视频，{len(a['mechanisms'])} 条全局机制")
    print("对标拆解与视频提示词.md: 已更新为精简版")


if __name__ == "__main__":
    main()
