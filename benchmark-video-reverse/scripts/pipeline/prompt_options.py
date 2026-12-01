#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成器侧手工干预开关。

这四类改动原先靠人手改生成的 txt（换一条片子就得重来一遍，也是「同一个 skill
产出差异大」的根源），现在固化成三个可复用的后处理函数：

  strip_text_props  隐去引号内的纯数字/字母道具（"999.9" 价签、编号）
                    —— 文字渲染是模型弱项，写进提示词只会出乱码
  limit_shots       镜头数上限：原片几处硬切就几镜，AI 生成的 12s 塞 6 镜必碎
  cap_dialogue      台词密度上限（中文可发声字/秒），超了删整句而不是赶语速

默认全部关闭，保证与旧产物逐字节一致。
"""
from __future__ import annotations

import re

# 引号里的纯数字/字母串（价签、编号、型号）
_PROP_QUOTED = re.compile(r'["“]([0-9A-Za-z][0-9A-Za-z.．%:／/\- ]{1,15})["”]')
_PROP_SAMPLE = re.compile(r'["“]([0-9A-Za-z][0-9A-Za-z.．%:／/\- ]{1,15})["”]\s*字样')
_SPOKEN = re.compile(r"[\u4e00-\u9fff0-9A-Za-z]")
# 镜头语法单元：投喂版是单段落（换行会被消洗掉），按「镜头N：…；」切，不靠空行
_SHOT_RUN = re.compile(r"(?:镜头(?:\d+)?：[^；]*；)+")
_SHOT_SEG = re.compile(r"(镜头(\d+)?：[^；]*；)")
_DIALOGUE = re.compile(r"\{[^{}]*用中文说：“[^”]*”\}")


def strip_text_props(text: str) -> str:
    """「表面压印“999.9”字样」→「表面压印数字」；其余引号内数字串 →「数字」。"""
    text = _PROP_SAMPLE.sub("数字", text)
    return _PROP_QUOTED.sub("数字", text)


def limit_shots(text: str, max_shots: int) -> str:
    """镜头超过 max_shots 时，把余下机位合并成「保持第 N 镜机位」。

    只保留带序号的前 max_shots 段；无序号（原片派生的「结尾切到…」）且已超出
    上限的机位描述一并丢弃，避免和正文结尾抢画面。
    """
    if max_shots <= 0:
        return text
    run = _SHOT_RUN.search(text)
    if not run:
        return text
    segs = _SHOT_SEG.findall(run.group(0))
    numbered = [s for s in segs if s[1]]
    if len(numbered) <= max_shots:
        return text
    kept: list[str] = []
    for seg_text, num in segs:
        if num and len(kept) < max_shots:
            kept.append(seg_text)
    tail = "后续阶段保持镜头%d的机位，不新增运镜。" % max_shots
    after = text[run.end():]
    # 紧跟着的无序号机位残留（原片派生的「结尾切到…」）会和正文结尾抢画面，丢掉
    after = re.sub(r"^镜头(?![0-9])[^；]*；", "", after)
    return text[:run.start()] + "".join(kept) + tail + after


def cap_dialogue(text: str, seconds: float, max_cps: float) -> str:
    """按可发声字/秒删整句台词；只算念出来的字，且保护结尾两句（笑点）。"""
    if max_cps <= 0 or seconds <= 0:
        return text
    budget = max_cps * seconds
    matches = list(_DIALOGUE.finditer(text))

    def said(m: re.Match) -> str:
        inner = re.search(r"：“(.*)”", m.group(0))
        return inner.group(1) if inner else m.group(0)

    sizes = [len(_SPOKEN.findall(said(m))) for m in matches]
    if sum(sizes) <= budget:
        return text

    keep_last = min(2, len(matches))
    keep = set(range(len(matches) - keep_last, len(matches)))
    used = sum(sizes[i] for i in keep)
    for i in range(len(matches)):
        if i in keep:
            continue
        if used + sizes[i] <= budget:
            used += sizes[i]
            keep.add(i)

    out = text
    for i in reversed(range(len(matches))):
        if i not in keep:
            m = matches[i]
            out = out[:m.start()] + out[m.end():]
    out = re.sub(r"[；;]\s*[；;]", "；", out)
    out = re.sub(r"\s+([。；])", r"\1", out)
    out = re.sub(r"[；;]\s*([。])", r"\1", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out
