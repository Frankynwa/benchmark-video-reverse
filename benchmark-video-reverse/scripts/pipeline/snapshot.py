#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""后端产物：把精简网页打包成自包含 HTML（无需启动服务，双击即看）。

内容只有：视频内容 / 爆点 / 完整 Seedance 逆向提示词。
数据来自 dataset.json + analyzer.build；抓取与分析逻辑不进网页。
"""
from __future__ import annotations

import json
from pathlib import Path

import analyzer
import collector

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
OUT_MAIN = ROOT / "对标拆解与视频提示词.html"
OUT_SNAPSHOT = ROOT / "对标逆向工作台_离线快照.html"
OUT_MD = ROOT / "对标拆解与视频提示词.md"


def main() -> None:
    data = json.loads(collector.DATASET.read_text(encoding="utf-8"))
    result = analyzer.build(data)
    by_id = {a["id"]: a for a in result["videos"]}
    chk = ROOT / "references" / "evidence" / "svml_check.json"
    payload = {
        "generated_at": data.get("generated_at"),
        "stats": data.get("stats", {}),
        "videos": [{**v, "analysis": by_id.get(v["id"], {})} for v in data["videos"]],
        "svml_check": json.loads(chk.read_text(encoding="utf-8")) if chk.exists() else {},
    }

    tpl = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    # SVML 源码里含 </script>，内嵌 JSON 必须转义斜杠，否则会提前闭合宿主 <script>
    payload_js = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    page = tpl.replace('<link rel="stylesheet" href="/static/style.css">', f"<style>\n{css}\n</style>")
    page = page.replace(
        "<script>window.__DATA__ = null; window.__MEDIA__ = null;</script>",
        "<script>window.__DATA__ = " + payload_js
        + '; window.__MEDIA__ = "references/evidence/";</script>',
    )
    page = page.replace('<script src="/static/app.js"></script>', f"<script>\n{js}\n</script>")
    page = page.replace("<title>对标原视频 · Seedance 2.0 逆向提示词</title>",
                        "<title>对标原视频 · Seedance 2.0 逆向提示词（离线版）</title>")
    for marker in ('<link rel="stylesheet" href="/static/style.css">',
                   "<script>window.__DATA__ = null; window.__MEDIA__ = null;</script>",
                   '<script src="/static/app.js"></script>',
                   "<title>对标原视频 · Seedance 2.0 逆向提示词</title>"):
        if marker in page:
            raise RuntimeError(f"snapshot 模板替换未生效（模板被改动？）：{marker[:60]}")

    for p in (OUT_MAIN, OUT_SNAPSHOT):
        p.write_text(page, encoding="utf-8")
        print(f"{p.name}: {p.stat().st_size // 1024} KB / {len(payload['videos'])} 条")
    OUT_MD.write_text(analyzer.build_markdown(data, result), encoding="utf-8")
    print(f"{OUT_MD.name}: 精简表格 + 全部提示词")


if __name__ == "__main__":
    main()
