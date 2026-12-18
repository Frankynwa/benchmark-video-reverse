#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把对标原视频的逆向事实，组装成一段完整、可直接投喂 Seedance 的提示词。

写法依据本机安装的官方 Hypit 资料：
  - @hypit/seedance-kits/kits/speaker-v1.svs
    固定块 BASE / SCRIPT CONTRACT / HYGIENE + 轴 COMPOSITION / CAMERA /
    EDIT RHYTHM / PERFORMANCE / GESTURE + 槽位 DIALOGUE / ACTION DIRECTION
  - hypit/references/playbooks/craft/video-direction.md
    「提示词只写生成场景里随时间可见的东西」；给表演者与相机、道具、
    场景建立真实物理关系；用具体可见语言，不用隐喻
  - hypit/references/creation/reference-video.md
    ANALYSIS / TIMELINE 的源时间码分段，用于把实测切点与留白落成 TIMELINE

事实来源（全部来自后端实测，不臆测画面）：
  - dataset.json：时长 / 分辨率 / 帧率 / 0.25 阈值硬切点 / 静音段
  - visual_notes.json：36 条逐秒网格图画面识读（场景/角色/道具/动作/镜头/字幕/收尾）
"""
from __future__ import annotations

import json, os, re
from pathlib import Path

import prompt_options

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"

_notes_cache: dict[str, dict] | None = None


def notes() -> dict[str, dict]:
    global _notes_cache
    if _notes_cache is None:
        p = EV / "visual_notes.json"
        _notes_cache = ({x["id"]: x for x in json.loads(p.read_text(encoding="utf-8"))}
                        if p.exists() else {})
    return _notes_cache


_half_cache: dict[str, dict] | None = None


def half_notes() -> dict[str, dict]:
    """0.5s 抽帧重建的时间线事实；优先于 1s 网格的旧识读。"""
    global _half_cache
    if _half_cache is None:
        f = EV / "visual_notes_half.json"
        _half_cache = ({x["id"]: x for x in json.loads(f.read_text(encoding="utf-8"))}
                       if f.exists() else {})
    return _half_cache


def _speaker(who: str) -> str:
    """归一化说话主体。

    防御：识读 agent 偶尔把「举着手机的人」错当说话人（画面下方第一人称
    拍摄者的手一直举着手机，但全程不说话）。这类非角色主体一律回退到对白
    主体，避免错标直接写进提示词的 {XX用中文说:...}。
    """
    w = (who or "").strip()
    # 「画外男声/画外女声/店员在画外」是确有台词的场外声源，先按画外音保留，
    # 不要被下面的拍摄者规则吞成「画面角色」（第一人称系列里男朋友全程在画外说话）。
    if "画外" in w or re.search(r"男声|女声", w):
        return "画外音"
    if not w or re.search(r"拍摄者|手机持有者|举手机|录像者|镜头持有者|举着手机", w) or "微信消息" in w:
        # 错标主体（拍录者的手/屏幕消息）回退通用主体，不冒充具体角色说话
        return "画面角色"
    # 非人物主体兜底：标语/文字/拟声/道具不会张嘴说话，避免生成
    # 「{摊位标语（画外）用中文说:…}」这种明显错误的提示词。
    # 正常数据应在 check_speakers.py 里已修正，这里只作最后一道防线。
    if re.search(r"标语|招牌|横幅|字幕|文字|消息|拟声|音效|道具|标签", w):
        return "画外音"
    return w


def _lines_text(lines) -> str:
    """把某段真实台词写成 Seedance 2.0 的逐字对白标记。"""
    out = []
    for x in lines or []:
        if isinstance(x, dict):
            who, text = _speaker(x.get("who")), str(x.get("text") or "").strip()
        else:
            who, text = "画面角色", str(x).strip()
        if text and text != "看不清":
            out.append("{" + f"{who}用中文说：“{text}”" + "}")
    return " ".join(out)


def _split_action(action: str) -> list[str]:
    parts = [x.strip() for x in re.split(r"[→>]+", action or "") if x.strip()]
    if len(parts) == 1:
        parts = [x.strip() for x in re.split(r"[；;]", parts[0]) if x.strip()]
    return parts or ["两人对白起手"]


def _overlap(a: str, b: str) -> float:
    """两个短句的汉字重合度，用来避免把同一件事写两遍。"""
    sa = set(re.findall(r"[\u4e00-\u9fff]", a))
    sb = set(re.findall(r"[\u4e00-\u9fff]", b))
    return len(sa & sb) / max(1, min(len(sa), len(sb)))


def _tidy(x: str) -> str:
    """去掉识读记录里「不确定 / 看不清」这类不能进提示词的措辞。"""
    parts = [p.strip() for p in re.split(r"[，,；;/]", x or "")]
    kept = [p for p in parts if p and not any(k in p for k in ("不确定", "看不清", "疑似"))]
    return "，".join(kept) or "画面保持稳定"


def clean_roles(raw: str) -> str:
    """识读的角色口吻归一成一句稳定的形象锚；无识读时中性兜底（不套示例剧人设）。"""
    raw = (raw or "").strip()
    return raw or "识读数据不足：角色设定以识读记录为准"


# 纯外观名（黑企鹅 / 绿企鹅 / 企鹅娃娃 / 灰色恐龙…）不是角色名：
# 观众认不出是谁、模型也没有锚，等于把 IP 自带的流量整段丢掉。
_APPEARANCE_ONLY = re.compile(
    r"^(?:[黑白绿粉蓝黄红灰金银紫橙]{1,2}色?)?"
    r"(?:(?:企鹅|恐龙|娃娃|玩偶|小熊|猫咪|狗狗|机器人|角色)){1,2}"
    r"\s*(?:[（(][^）)]*[）)])?$"
)


def is_appearance_only(roles: str) -> bool:
    """判断 roles 是否只是「颜色+物种」的外观名。"""
    for part in re.split(r"[、，,；;/]", roles or ""):
        p = part.strip()
        if p and _APPEARANCE_ONLY.match(p):
            return True
    return False


def ip_line(hn: dict) -> str:
    """角色 IP 溯源句：名字 + 出处 + 标志道具的梗。未溯源时不出句（不编造）。"""
    ip = (hn.get("ip") or "").strip()
    if not ip or "未溯源" in ip:
        return ""
    return f"角色身份（按此还原形象）：{ip.rstrip('。')}。"


def publish_topics(v: dict, hn: dict) -> str:
    """发布侧话题清单：这条片子能进哪个话题池，决定分发，不写进画面提示词。"""
    tags = [str(t).strip() for t in (hn.get("topics") or []) if str(t).strip()]
    if not tags:
        tags = [str(t).strip() for t in (v.get("tags") or []) if str(t).strip()]
    tags = [t if t.startswith("#") else f"#{t}" for t in tags]
    return "发布话题：" + " ".join(dict.fromkeys(tags)) if tags else ""


def scrub_timecodes(text: str) -> str:
    """投喂版出口消洗：区间/单点绝对时间码与剥除后留下的碎片一并清掉。

    识读文本里的时间码有三种形态，只剥 `<num>s` 会留下 `（24.0–）`、
    `起双手持剑`、`（）` 这类碎片，直接进提示词会让 2.0 读到废词：
      1. 区间：0.0s–3.0s / 24.0–25.5s / 27.6-31s（至少一侧带 s 单位才剥，
         避免误伤「2-3 只」这类真实数量）
      2. 单点：34.5s
      3. 剥除残渣：空括号、括号内只剩数字或「起」、句首孤立的「起」
    """
    t = str(text or "")
    # 区间：左侧带单位（0.0s–3.0s / 0.0s–3.0）
    t = re.sub(r"[0-9]+(?:\.[0-9]+)?\s*s\s*[–—\-~至]\s*[0-9]+(?:\.[0-9]+)?\s*s?", "", t)
    # 区间：仅右侧带单位（24.0–25.5s）
    t = re.sub(r"[0-9]+(?:\.[0-9]+)?\s*[–—\-~至]\s*[0-9]+(?:\.[0-9]+)?\s*s", "", t)
    # 单点（带单位）
    t = re.sub(r"[0-9]+(?:\.[0-9]+)?\s*s", "", t)
    # 括号内只剩数字/范围（区间右端被剥后留下的 `（24.0–）`）
    t = re.sub(r"[（(]\s*[0-9]+(?:\.[0-9]+)?\s*[–—\-~]?\s*[）)]", "", t)
    # 括号内只剩「起」或全空
    t = re.sub(r"[（(]\s*[起在]?\s*[）)]", "", t)
    # 句首/句读后孤立的「起」（34.5s起 → 起）
    t = re.sub(r"(^|[，。；：、])\s*起", r"\1", t)
    t = re.sub(r"([，。；、])\s+", r"\1", t)
    t = re.sub(r"([，、；])\s*(?=[，、；])", "", t)
    t = re.sub(r"([，。；、])\1+", r"\1", t)
    return t


def _pause(v: dict) -> tuple[float, float]:
    """返回 (留白起点, 留白长度)。有实测静音用实测值，否则用 0.4s 设计值。"""
    dur = float(v.get("duration") or 12)
    cand = [s for s in (v.get("silences") or [])
            if 0.25 <= float(s.get("duration") or 0) <= 1.2
            and float(s.get("start") or 0) > dur * 0.35]
    if cand:
        s = cand[-1]
        return float(s["start"]), float(s["duration"])
    return round(max(dur - 3.0, dur * 0.6), 2), 0.4


_MUSIC_KEYS = ("音乐", "歌", "播放器", "歌词", "music", "song", "candy", "track")


def _has_music(hn: dict) -> bool:
    """识读证据里出现音乐元素时，提示词保留音乐段落而不是一刀切'无配乐'。"""
    blob = (f"{hn.get('props', '')}{hn.get('ending', '')}{hn.get('scene', '')}"
            + "".join(str(s.get("text", "")) for s in hn.get("subtitles") or [])).lower()
    return any(k in blob for k in _MUSIC_KEYS)


def _hero_t(hn: dict, first_frame: str | None) -> float | None:
    """best 首帧模式：最强一格 = hook 描述与各拍文本重合度最高的一拍，返回其起点秒数。
    hook 是散文无时间码，用重合度定位；否则 None（用原片首帧）。"""
    if (first_frame or os.environ.get("BENCHMARK_FIRST_FRAME", "original")).lower() != "best":
        return None
    hook = str(hn.get("hook") or "")
    beats = hn.get("beats") or []
    if not hook or not beats:
        return None
    best, score = None, 0.0
    for b in beats:
        txt = str(b.get("action") or "") + " " + " ".join(str(l.get("text") or "") for l in (b.get("lines") or []))
        s = _overlap(hook, txt)
        if s > score:
            best, score = b, s
    if not best:
        return None
    m = re.match(r"(\d+(?:\.\d+)?)s?", str(best.get("from") or ""))
    return float(m.group(1)) if m else None


def build_strict_from_half(v: dict, hn: dict, first_frame: str | None = None, *,
                           max_shots: int = 0, strip_text: bool = False,
                           max_cps: float = 0.0) -> str:
    """用 0.5s 时间线事实生成投喂版：对白按真实阶段出现，硬切照实写。

    三个开关（默认全关）把原先靠手改 txt 的干预固化进生成器：
    max_shots 镜头上限 / strip_text 隐去文字道具 / max_cps 台词密度上限。
    """
    hero_t = _hero_t(hn, first_frame)
    hero_tag = "（原片最强一格截帧）" if hero_t is not None else ""  # 投喂/严格链契约=无时间戳，时间码只进档案版
    beats = hn.get("beats") or []
    cuts = hn.get("cuts") or []
    conn = ("开头", "接着", "随后", "再往后", "然后", "最后")
    seq = []
    for i, b in enumerate(beats):
        lead = conn[i] if i < len(conn) else "最后"
        dlg = _lines_text(b.get("lines"))
        act = (b.get("action") or "").strip("。； ")
        seq.append(f"{lead}，{act}" + (f"；{dlg}" if dlg else ""))
    action = "。".join(seq) + "。"

    # 机位描述从识读数据派生（剥时间码，按方言用镜头序号），不携带任何示例剧设定
    cams: list[str] = []
    for b in beats:
        c = re.sub(r"^[0-9.]+s\S*\s*", "", (b.get("camera") or "").strip()).strip("。； ")
        if c and c not in cams:
            cams.append(c)
    if not cams:
        cams = ["固定机位，不推不拉不摇不环绕"]
    if cuts:
        ending_txt = ((hn.get("ending") or "反转画面").replace("硬切后", "", 1).strip("。； ，"))
        cams.append(f"结尾切到{ending_txt}，固定机位")
    camera = "".join(f"镜头{i + 1}：{c}；" for i, c in enumerate(cams[:7]))

    # 全模态参考模式（dataset 条目带 "ref_video": true 时）：按官方方言重复绑定素材
    ref = ""
    if v.get("ref_video"):
        ref = "参考 @视频1 的运镜（重复绑定：运镜 @视频1）、参考 @视频1 的动作与节奏；"

    audio = ("【字幕】画面下方内嵌中文对白字幕，逐句对应上述台词并与口型同步。"
             + ("（音乐）保留识读到的音乐段落；<声音>人声对白与原片音效。"
                if _has_music(hn)
                else "<声音>人声对白为主，环境底噪轻；（音乐）全程无配乐，不新增音效。"))

    out = "\n".join([
        f"{ref}@图片1{hero_tag} 作为首帧（人物 @图片1、场景 @图片1）。"
        f"{ip_line(hn)}{hn.get('roles') or ''}。"
        f"场景：{hn.get('scene') or ''}；可见道具：{hn.get('props') or ''}；"
        "自然光，柔和高光，竖屏手机短视频质感。",
        "",
        camera,
        "",
        action,
        "",
        audio,
        "",
        "约束：全片人物脸型、体块比例、配色与识别特征不变；道具按上述文字与颜色复现；"
        "不新增文字、水印、Logo、片头片尾；不出现写实人脸；不新增角色；不换场景。",
    ])
    # 投喂版出口消洗：识读文本里带的绝对时间码不进 2.0 提示词（响应镜头序号、不响应时间戳）
    return _apply_options(scrub_timecodes(out), v, max_shots, strip_text, max_cps)


def _apply_options(out: str, v: dict, max_shots: int, strip_text: bool, max_cps: float) -> str:
    """两种识读格式共用后处理，默认不改动原始提示词。"""
    if strip_text:
        out = prompt_options.strip_text_props(out)
    if max_shots:
        out = prompt_options.limit_shots(out, max_shots)
    if max_cps:
        out = prompt_options.cap_dialogue(out, float(v.get("duration") or 12), max_cps)
    return out


def build_from_half(v: dict, hn: dict, first_frame: str | None = None) -> str:
    """完整档案版：保留实测时间码与全量字幕，供人读与二次改编。"""
    hero_t = _hero_t(hn, first_frame)
    img1_role = f"为原片 {hero_t:.1f}s 最强一格截帧（爆点直给）" if hero_t is not None else "为原片首帧"
    dur = float(v.get("duration") or 12)
    seconds = min(15, max(4, int(round(dur))))
    w, h, fps = v.get("width") or 720, v.get("height") or 1280, v.get("fps") or 30
    cuts = hn.get("cuts") or []
    tl = []
    for b in hn.get("beats") or []:
        dlg = _lines_text(b.get("lines"))
        tl.append(f"{b.get('from','0.0s')}–{b.get('to',f'{dur:.2f}s')}："
                  f"{b.get('action','')}" + (f"｜{dlg}" if dlg else ""))
    subs = "；".join(f"{x.get('t','')}「{x.get('text','')}」" for x in hn.get("subtitles") or [])
    return "\n".join([
        f"【SEEDANCE 2.0 完整逆向提示词】{v['id']} · {v.get('clean_title') or v.get('title','')}",
        f"生成参数：时长 {seconds}s ｜ 竖屏 9:16 ｜ {w}×{h} ｜ {fps}fps ｜ "
        f"@图片1 {img1_role}（原片 {dur:.1f}s → 生成 {seconds}s；TIMELINE 为原片实测时间码，供拆段参考）",
        "",
        "BASE",
        f"@图片1 作为角色与场景参考，完整保留画面中的{hn.get('roles') or ''}。"
        f"场景：{hn.get('scene') or ''}；可见道具：{hn.get('props') or ''}。",
        *([ip_line(hn)] if ip_line(hn) else []),
        "",
        "COMPOSITION",
        f"{hn.get('scene') or ''}；角色与道具的空间关系保持不变。",
        "",
        "CAMERA",
        ("固定机位；在 " + "、".join(cuts) + " 硬切；其余时间保持同一镜头。"
         if cuts else "固定机位，不推不拉不摇不环绕，一镜到底。"),
        "",
        "EDIT RHYTHM",
        (f"按实测 {len(cuts)} 处硬切切换，不按秒强制切镜；画面变化主要靠对白、表情和道具递换。"
         if cuts else "一镜到底、不设剪辑点；画面变化靠对白、表情和道具递换。"),
        "",
        "PERFORMANCE",
        f"{hn.get('hook') or ''}；表情克制递升，笑点落在最后一帧。",
        "",
        "GESTURE",
        "按识读动作执行，幅度贴近原片；不做大幅位移与夸张形变。",
        "",
        "TIMELINE",
        *tl,
        "",
        "DIALOGUE / 字幕",
        f"画面内全程内嵌中文对白字幕，逐句对应台词并与口型同步；原片字幕按时间顺序：{subs}。",
        "",
        "AUDIO",
        ("（音乐）保留识读到的音乐段落；<声音>人声对白与原片音效。" if _has_music(hn)
         else "人声对白为主，环境底噪轻；笑点前留白；不加背景音乐，不新增音效。"),
        "",
        "HYGIENE",
        "保留原片已有的画面内中文对白字幕与道具文字；不新增文字、水印、Logo、片头片尾；"
        "不出现写实人脸；不做夸张形变与崩脸；不新增角色；不换场景。",
        *(["", "PUBLISH / 发布侧", publish_topics(v, hn),
           "（此段不进生成提示词，只决定发布时挂哪些话题，进入对应话题池）"]
          if publish_topics(v, hn) else []),
    ])


def build(v: dict) -> str:
    hn = half_notes().get(v["id"])
    if hn and hn.get("beats"):
        return build_from_half(v, hn)
    n = notes().get(v["id"], {})
    dur = float(v.get("duration") or 12)
    seconds = min(15, max(4, int(round(dur))))  # Seedance standard/fast/mini：4–15 整数秒
    w, h, fps = v.get("width") or 720, v.get("height") or 1280, v.get("fps") or 30
    cuts = (v.get("cuts") or {}).get("0.25") or []
    pstart, plen = _pause(v)
    pend = min(pstart + plen, dur)

    scene = re.sub(r"[，,]\s*真实[^，。]*?(?:实拍|合成)[^，。]*$", "", n.get("scene") or "日常真实场景")
    roles = clean_roles(n.get("roles") or "")
    props = n.get("props") or "日常道具"
    if "看不清" in props or "不确定" in props:
        props = "与场景相称的日常道具"
    ending = _tidy(n.get("ending") or "翻车收尾")
    expression = n.get("expression") or "夸张"
    shot = _tidy(n.get("shot") or "固定机位近景")
    subtitle = n.get("subtitle") or "看不清"
    sub_line = ("画面内全程内嵌中文对白字幕，逐句对应台词并与口型同步"
                if any(k in subtitle for k in ("看不清", "不确定", "疑似", "似有"))
                else f"画面内全程内嵌中文对白字幕，逐句对应台词并与口型同步；原片字幕：{_tidy(subtitle)}")

    parts = _split_action(n.get("action", ""))
    s0 = parts[0]
    if len(parts) >= 3:
        s1 = "，".join(parts[1:-1])
        s3 = parts[-1]
    elif len(parts) == 2:
        s1, s3 = parts[1], ending
    else:
        s1, s3 = parts[0] + "，靠对白误会与道具递换逐次递进", ending
    if _overlap(s3, ending) < 0.5 and ending not in s3:
        s3 = f"{s3}；{ending}"

    if cuts:
        cut_txt = "、".join(f"{c:.2f}s" for c in cuts[:6])
        composition = f"固定机位近景，两个角色保持左右站位与背景关系不变；源片镜头结构：{shot}"
        camera = (f"全程固定机位，不推不拉不摇不环绕，只在 {cut_txt} 做必要切换，"
                  f"共 {len(cuts)} 处，其余时间保持同一镜头")
        rhythm = f"不按秒强制切镜，只在上述 {len(cuts)} 处切换；画面变化主要靠表演、表情和道具递换产生"
    else:
        composition = f"固定机位中近景，两个角色保持左右站位与背景关系不变；源片镜头结构：{shot}"
        camera = "全程固定机位，不推不拉不摇不环绕，一镜到底"
        rhythm = "一镜到底、不设剪辑点；画面变化只由表情、对白和道具递换产生"

    if "面无表情" in expression:
        perf = "全程面无表情、一本正经地耍赖，靠动作幅度与道具递换制造反差，笑点落在最后一帧"
    else:
        perf = (f"一本正经地耍赖，{expression}表情但克制递升：皱眉 → 张嘴争辩 → 结尾突然收住；"
                "语气认真、语速偏快，笑点落在最后一帧")

    _ht = _hero_t(half_notes().get(v["id"]) or {}, None)  # 本函数无 first_frame 参数，走环境变量
    img1_role = f"为原片 {_ht:.1f}s 最强一格截帧（爆点直给）" if _ht is not None else "为原片首帧"
    return "\n".join([
        f"【SEEDANCE 2.0 完整逆向提示词】{v['id']} · {v.get('clean_title') or v.get('title','')}",
        f"生成参数：时长 {seconds}s ｜ 竖屏 9:16 ｜ {w}×{h} ｜ {fps}fps ｜ "
        f"@图片1 {img1_role}（角色与场景参考）",
        "",
        "BASE",
        f"@图片1 作为角色与场景参考，完整保留画面中的{roles}；全片脸型、体块比例、配色与识别特征不变。",
        f"场景：{scene}；可见道具：{props}。真实场景实拍 + Q 版 3D 角色合成，自然光，柔和高光，"
        "无景深虚化，画面干净，竖屏手机短视频质感。",
        "",
        "COMPOSITION",
        composition + "。",
        "",
        "CAMERA",
        camera + "。",
        "",
        "EDIT RHYTHM",
        rhythm + "。",
        "",
        "PERFORMANCE",
        perf + "。",
        "",
        "GESTURE",
        "小幅度手部动作与道具递换，真人手从画外递入道具；不做大幅度全身位移，不做夸张形变。",
        "",
        "TIMELINE",
        f"0–2.00s：{s0}，无片头直接入戏。",
        f"2.00–{pstart:.2f}s：{s1}；同机位对白推进，不切镜。",
        f"{pstart:.2f}–{pend:.2f}s：笑点前 {plen:.2f}s 静音留白，画面保持不动、不切镜。",
        f"{pend:.2f}–{dur:.2f}s：{s3}；硬停在笑点上，不加片尾。",
        "",
        "DIALOGUE / 字幕",
        sub_line + "。",
        "",
        "AUDIO",
        f"人声对白为主，环境底噪轻；笑点前留白 {plen:.2f}s；不加背景音乐，不新增音效。",
        "",
        "HYGIENE",
        "保留原片已有的画面内中文对白字幕；不新增文字、水印、Logo、片头片尾；不出现写实人脸；"
        "不做夸张形变与崩脸；不新增角色；不换场景。",
    ])


def build_all(dataset: dict) -> dict[str, str]:
    return {v["id"]: build(v) for v in dataset.get("videos", [])}


# ---------------------------------------------------------------------------
# 严格 Seedance 2.0 方言 · 可直接粘贴进即梦输入框的投喂版
#
# 依据本机两份官方资料（与上面的 Hypit kits 骨架不是同一套写法）：
#   <skills>/short-drama-video-prompts/references/seedance-2.0.md
#     · 正文按「主体 + 动作细节 + 场景 + 光色 + 运镜 + 视觉形态 + 约束」写
#     · 2.0 响应「镜头1：」序号，不响应时间戳（中文 500 字是建议值，非硬上限，本项目不截断）
#     · 对白 {角色用中文说：“逐字台词”}；音效 <声音>；音乐（音乐）
#     · 显式开启字幕才用【字幕】，并说明承载面与位置
#   <skills>/seedance2-skill-zh/SKILL.md
#     · @图片1 作为首帧；每次提及素材重复绑定；4–15 秒整数时长
#     · 不支持写实真人脸素材
# ---------------------------------------------------------------------------

_SUB_BAD = ("看不清", "不确定", "疑似", "似有", "全程内嵌")


def _dialogue_lines(subtitle: str) -> list[str]:
    """把网格图识读到的原片字幕拆成逐字台词（最多 3 句）。"""
    s = subtitle or ""
    if not s or any(k in s for k in _SUB_BAD):
        return []
    quoted = re.findall(r"[「『“]([^」』”]+)[」』”]", s)
    parts = quoted or [p.strip() for p in re.split(r"[／/、，,；;]", s) if p.strip()]
    return [p.strip("，。！？ ") for p in parts[:3] if 0 < len(p.strip("，。！？ ")) <= 24]


def _clip(s: str, n: int) -> str:
    """按分隔符边界截断，不留半截词。"""
    s = (s or "").strip("，。； ")
    if len(s) <= n:
        return s
    cut = s[:n]
    for sep in ("、", "，", "；"):
        idx = cut.rfind(sep)
        if idx >= n * 0.5:
            return cut[:idx].strip("，。； ")
    return cut


def _cn_len(s: str) -> int:
    return len(re.sub(r"\s", "", s))


def build_strict(v: dict, first_frame: str | None = None, *, max_shots: int = 0,
                 strip_text: bool = False, max_cps: float = 0.0) -> str:
    """生成一段完整、无时间戳、无英文块名的 Seedance 2.0 方言提示词。

    只遵循 2.0 的语法规范（@ 绑定 / 镜头序号 / 逐字对白 / 声音文字标记），
    不按官方「建议 500 字」做字数压缩，场景、道具、动作与台词全部保留。
    """
    hn = half_notes().get(v["id"])
    if hn and hn.get("beats"):
        return build_strict_from_half(v, hn, first_frame, max_shots=max_shots,
                                      strip_text=strip_text, max_cps=max_cps)
    n = notes().get(v["id"], {})
    cuts = (v.get("cuts") or {}).get("0.25") or []

    roles = clean_roles(n.get("roles") or "")
    scene = re.sub(r"[，,]\s*真实[^，。]*?(?:实拍|合成)[^，。]*$", "",
                   n.get("scene") or "日常真实场景")
    props = n.get("props") or "与场景相称的日常道具"
    if "看不清" in props or "不确定" in props:
        props = "与场景相称的日常道具"
    ending = _tidy(n.get("ending") or "翻车收尾")
    expression = n.get("expression") or "夸张"

    parts = _split_action(n.get("action", ""))
    s0 = parts[0]
    if len(parts) >= 3:
        s1, s3 = "，".join(parts[1:-1]), parts[-1]
    elif len(parts) == 2:
        s1, s3 = parts[1], ending
    else:
        s1, s3 = "靠对白误会与道具递换逐次递进", ending
    if _overlap(s3, ending) < 0.5 and ending not in s3:
        s3 = f"{s3}；{ending}"

    dialogue = _dialogue_lines(n.get("subtitle") or "")
    speakers = ("画面角色",)  # 旧数据无 who 时不再编造示例剧人设

    # 旧版镜头段以句号结尾，只有一镜和两镜两种模板。
    if cuts and max_shots != 1:
        shot = (f"镜头1：固定机位近景，两个角色左右站位与背景关系不变；"
                f"镜头2：同一机位在动作转折处切换，全片共 {len(cuts)} 处硬切，"
                "不推不拉不摇不环绕。")
    else:
        shot = "镜头1：固定机位中近景，两个角色左右站位与背景关系不变，全程不推不拉不摇不环绕，一镜到底。"

    perf = ("全程面无表情、一本正经地耍赖" if "面无表情" in expression
            else f"一本正经地耍赖，{expression}表情但克制递升：皱眉 → 张嘴争辩 → 结尾突然收住")

    _ht = _hero_t(half_notes().get(v["id"]) or {}, None)  # 环境变量驱动（本函数走旧 notes 主链）
    hero_tag = "（原片最强一格截帧）" if _ht is not None else ""
    ref = ("参考 @视频1 的运镜（重复绑定：运镜 @视频1）、参考 @视频1 的动作与节奏；"
           if v.get("ref_video") else "")  # 旧主链此前漏定义（无 half notes 路径才走到）

    def assemble(k: int) -> str:
        cap = lambda x, base: _clip(x, base)
        lines = dialogue
        dlg = " ".join("{" + f"{speakers[0]}用中文说：“{q}”" + "}"
                       for i, q in enumerate(lines))
        if dlg:
            dlg_sep = dlg + "；"
        else:
            # 网格图未读出逐字字幕：只给对白语义方向，不编造台词。
            topic = re.sub(r"^咕嘎", "", v.get("clean_title") or "").strip()[:18]
            dlg_sep = f"两人用中文一来一回简短对话，内容围绕「{topic}」；"
        sub_line = ("【字幕】画面下方内嵌中文对白字幕，逐句对应上述台词并与口型同步。"
                    if dlg else
                    "【字幕】画面下方内嵌中文对白字幕，逐句对应台词并与口型同步。")
        return "\n".join([
            f"{ref}@图片1{hero_tag} 作为首帧（人物 @图片1、场景 @图片1）。"
            f"{cap(scene, 40)}，可见{cap(props, 45)}；"
            "真实场景实拍与 Q 版 3D 角色合成，自然光，柔和高光，无景深虚化，画面干净，竖屏手机短视频质感。",
            "",
            shot,
            "",
            f"开头无片头直接入戏，{cap(s0, 40)}；{dlg_sep}随后同机位对白推进，{cap(s1, 55)}；"
            f"{perf}，小幅度手部动作与道具递换，不做大幅位移与夸张形变；"
            f"话音落下后留一拍静默，画面保持不动；{cap(s3, 60)}，"
            "笑点落在最后一帧硬停，不加片尾。",
            "",
            f"{sub_line}<声音>人声对白为主，环境底噪轻；（音乐）全程无配乐，不新增音效。",
            "",
            "约束：全片人物脸型、体块比例、配色与识别特征不变；不新增文字、水印、Logo、片头片尾；"
            "不出现写实人脸；不新增角色；不换场景。",
        ])

    return _apply_options(assemble(0), v, max_shots, strip_text, max_cps)


def build_all_strict(dataset: dict, *, max_shots: int = 0, strip_text: bool = False,
                     max_cps: float = 0.0) -> dict[str, str]:
    """批量出投喂版。三个开关默认全关，产物与旧版逐字节一致。"""
    return {v["id"]: build_strict(v, max_shots=max_shots, strip_text=strip_text,
                                  max_cps=max_cps) for v in dataset.get("videos", [])}
