#!/usr/bin/env python3
"""交付前文本级自检：抓 md / 自包含 HTML 里单元测试抓不到的硬伤。

生成链跑通、单测全绿 ≠ 产物可用。分析法与消洗器都有「静默降级」路径，
失败时会照样吐出一份自相矛盾的成品。本脚本对产物正文做断言。

用法：
  python3 scripts/check_deliverable.py <workspace> [<workspace> ...]

检查项（任一失败，退出码 1）：
  1. 空时间占位     "镜头1：0.0-中景双人" / "40.5- 同机位"
                    —— 消洗正则把 "0.0-2.5s" 洗成 "0.0-"，只删了尾数没删整段
  2. 空括号 "（）"  —— 首帧 tag "（27.8s 最强一格）" 被洗成 "（）"
  3. 伪实测矛盾     —— 声称 "硬切 0 处"，但识读数据里明明有切点；
                    或 dataset.videos[].cuts 为 null 却断言 0（未实测冒充实测零）
  4. 播放合计错     —— 表头 "合计 0.0 万播放"（从已废弃的 stats 镜像读），
                    或与 dataset 的 view_count 求和不符
  5. 角色未溯源     —— roles 只是「黑企鹅/绿企鹅」这类外观名且无 ip；
                    或有 ip 却没有发布话题
  6. 投喂版缺方言骨架 —— 有 {@…} 对白却没有"用中文说"，或没有「镜头1：」
                    —— 机械特征是「绕过 seedance_prompt.build_all_strict 手写」

只依赖标准库；两个账号工作区一起传即可。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MD_NAME = "对标拆解与视频提示词.md"

# 整段时间码被删一半后残留的孤儿连字符，例如 "32.0- " / "0.0-中景"
ORPHAN_RANGE = re.compile(r"\d+\.\d+-\s*(?=[\u4e00-\u9fff（(【]|$)")
EMPTY_PAREN = re.compile(r"（）|\(\s*\)")
HARD_CUT_CLAIM = re.compile(r"硬切\s*(\d+)\s*处")
TOTAL_VIEWS = re.compile(r"合计\s*([\d.]+)\s*万播放")


# 投喂版方言骨架：手写提示词最容易丢的两样（实测：把 {角色用中文说：…} 写成 {台词}、
# 把「镜头1：」写成「Shot 1」）。缺任一项 = 不是生成器产出的。
DIALECT_SPEAKER = "用中文说"
DIALECT_SHOT = re.compile(r"镜头\s*[1-9一二三四五六七八九]")
DIALECT_FIRST_FRAME = "作为首帧"


def prompt_dialect_fails(text: str) -> list[str]:
    """逐段落检查「@图片1 作为首帧」开头的投喂版提示词是否保留方言骨架。

    只对含首帧绑定的段落生效，避免误伤档案版/说明文字。
    """
    out: list[str] = []
    for para in re.split(r"\n{2,}", text):
        if DIALECT_FIRST_FRAME not in para:
            continue
        head = para.strip().splitlines()[0][:36]
        if "{" in para and DIALECT_SPEAKER not in para:
            out.append(
                "对白缺说话人方言（段首：" + head + "）"
                "→ 必须写成 {角色用中文说：台词}，不能只写 {台词}"
            )
        if not DIALECT_SHOT.search(para):
            out.append(
                "缺镜头序号（段首：" + head + "）"
                "→ 必须写「镜头1：」「镜头2：…」，不写 Shot、不写时间码"
            )
    return out


def load_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def line_of(text: str, needle: str) -> int:
    for i, ln in enumerate(text.splitlines(), 1):
        if needle in ln:
            return i
    return 0


def check_workspace(ws: Path) -> list[str]:
    fails: list[str] = []
    md = ws / MD_NAME
    if not md.exists():
        return [f"缺少产物 {md}"]
    text = md.read_text(encoding="utf-8")
    ev = ws / "references" / "evidence"
    dataset = load_json(ev / "dataset.json") or {}
    notes = load_json(ev / "visual_notes_half.json")
    videos = dataset.get("videos") or []

    # 1) 空时间占位
    orphans = ORPHAN_RANGE.findall(text)
    if orphans:
        sample = re.search(r"\d+\.\d+-\s*[\u4e00-\u9fff（(【]?", text)
        fails.append(
            f"空时间占位 x{len(orphans)}（如「{sample.group(0).strip() if sample else orphans[0]}」，"
            f"第 {line_of(text, sample.group(0)) if sample else 0} 行）"
            "→ 消洗正则只删了尾段时间码，改为整段匹配 \\d+(\\.\\d+)?s\\s*[-–]\\s*\\d+(\\.\\d+)?s"
        )

    # 2) 空括号
    n_paren = len(EMPTY_PAREN.findall(text))
    if n_paren:
        fails.append(f"空括号 x{n_paren} → 首帧/时间 tag 去时间码后残留，生成 tag 前先判空")

    # 3) 伪实测矛盾（按条判定：同一段【内容详解】里既说 0 处又列出切点才算矛盾）
    claims = [int(x) for x in HARD_CUT_CLAIM.findall(text)]
    cuts_unmeasured = bool(videos) and all(
        (v.get("cuts") in (None, {}, [])) for v in videos if isinstance(v, dict)
    )
    zero_blocks = []
    for para in re.split(r"\n{2,}", text):
        if "【实测量测】" not in para:
            continue
        claimed_zero = any(int(x) == 0 for x in HARD_CUT_CLAIM.findall(para))
        listed = "硬切" in para and re.search(r"固定机位，\d", para)   # 同段列了切点清单
        if claimed_zero and listed:
            zero_blocks.append(para.splitlines()[0][:40])
    if zero_blocks or (claims and 0 in claims and cuts_unmeasured):
        fails.append(
            f"伪实测矛盾：「硬切 0 处」x{len(zero_blocks) or len(claims)}"
            + (f"（段首：{zero_blocks[0]}）" if zero_blocks else "")
            + f"；dataset cuts={'未实测(null)' if cuts_unmeasured else '有'}"
            " → 检查分析器里所有格式化测量值的调用点，不只改标签函数"
        )

    # 4) 播放合计
    m = TOTAL_VIEWS.search(text)
    if m:
        shown = float(m.group(1))
        real = sum(int(v.get("view_count") or 0) for v in videos if isinstance(v, dict)) / 10000
        if shown == 0 and real > 0:
            fails.append(f"表头「合计 {shown} 万播放」= 0，dataset 实际 {real:.1f} 万 → 表头还在读已废弃的 stats['total_views']")
        elif real > 0 and abs(shown - real) > max(1.0, real * 0.02):
            fails.append(f"表头「合计 {shown} 万播放」与 dataset 求和 {real:.1f} 万不符")
    # 5) 角色未溯源：roles 只是「颜色+物种」的外观名，且没有 ip 字段。
    #    这种产物读起来通顺，但观众认不出角色是谁、发布也进不了话题池，
    #    等于把 IP 自带的流量整段丢掉（实测踩坑：咕咕嘎嘎被写成「黑企鹅」）。
    APPEARANCE_ONLY = re.compile(
        r"^(?:[黑白绿粉蓝黄红灰金银紫橙]{1,2}色?)?(?:企鹅|恐龙|娃娃|玩偶|小熊|猫咪|狗狗|机器人|角色){1,2}"
        r"\s*(?:[（(][^）)]*[）)])?$")
    weak, has_topics = [], []
    for note in (notes or []):
        if not isinstance(note, dict):
            continue
        roles = str(note.get("roles") or "")
        looks_weak = any(APPEARANCE_ONLY.match(p.strip()) for p in re.split(r"[、，,；;/]", roles) if p.strip())
        if looks_weak and not str(note.get("ip") or "").strip():
            weak.append(f"{note.get('id', '?')}: {roles[:28]}")
        if str(note.get("ip") or "").strip() and not (note.get("topics") or []):
            has_topics.append(str(note.get("id", "?")))
    if weak:
        fails.append(
            f"角色未溯源 x{len(weak)}（如「{weak[0]}」）→ 识读只写了外观名，没有 IP 名字与出处；"
            "观众认不出是谁、发布也没有话题池，等于丢掉 IP 流量（参考 references/reading_prompt.md 的 IP 溯源节）"
        )
    if has_topics:
        fails.append(
            f"有 IP 但缺发布话题 x{len(has_topics)}（{', '.join(has_topics[:3])}）"
            " → 话题标签是分发入口，补齐 notes.topics 或 dataset.tags"
        )

    # 6) 投喂版缺方言骨架：手写提示词代替生成器产出的机械特征。
    #    生成器（seedance_prompt.build_all_strict）默认就带「@图片1 作为首帧」+
    #    「镜头1：」+「{角色用中文说：…}」；缺任一项说明有人绕过生成器手写了。
    fails.extend(prompt_dialect_fails(text))

    return fails


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    bad = 0
    for arg in argv[1:]:
        ws = Path(arg).expanduser()
        fails = check_workspace(ws)
        print(f"[{'FAIL' if fails else 'PASS'}] {ws}")
        for f in fails:
            print(f"  - {f}")
        bad += bool(fails)
    print(f"\n{len(argv) - 1} 个工作区，{bad} 个不达标")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
