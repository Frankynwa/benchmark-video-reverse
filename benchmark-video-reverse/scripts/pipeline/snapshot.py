#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""后端产物：把精简网页打包成自包含 HTML（无需启动服务，双击即看）。

内容只有：视频内容 / 爆点 / 完整 Seedance 逆向提示词。
数据来自 dataset.json + analyzer.build；抓取与分析逻辑不进网页。
"""
from __future__ import annotations

import json, sys
import base64, mimetypes
from pathlib import Path as _P
from pathlib import Path

import analyzer
import collector

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
OUT_MAIN = ROOT / "对标拆解与视频提示词.html"
OUT_SNAPSHOT = ROOT / "对标逆向工作台_离线快照.html"
OUT_MD = ROOT / "对标拆解与视频提示词.md"


def _embed_media(page: str) -> str:
    """媒体转 data URI 内嵌：输出单文件自包含 HTML（双击即看、可直接外发）。

    app.js 的媒体 URL 是运行时拼接表达式（MP + 'clips/' + v.id + '.mp4'），
    逐字面量替换无效；这里注入 __MEDIA_MAP__ 并把 4 处表达式改成运行时查表
    （每视频各自命中自己的 data URI），查不到回落原路径。
    """
    ds = json.loads((ROOT / "references" / "evidence" / "dataset.json").read_text(encoding="utf-8"))
    ev = ROOT / "references" / "evidence"
    media: dict[str, str] = {}
    missing = 0
    for v in ds.get("videos", []):
        vid = v["id"]
        for rel in (f"thumbs/{vid}.jpg", f"grids/{vid}.jpg", f"clips/{vid}.mp4"):
            p = ev / rel
            if p.exists():
                media[rel] = "data:" + (mimetypes.guess_type(str(p))[0] or "application/octet-stream") + \
                    ";base64," + base64.b64encode(p.read_bytes()).decode()
            else:
                missing += 1
    mjs = json.dumps(media, ensure_ascii=False).replace("</", "<\\/")
    page = page.replace('window.__MEDIA__ = "references/evidence/";</script>',
                        'window.__MEDIA__ = "references/evidence/";'
                        ' window.__MEDIA_MAP__ = ' + mjs + ';</script>')
    for key in ("thumbs/", "grids/", "clips/"):
        expr = f"MP + '{key}' + v.id + '.{'mp4' if key == 'clips/' else 'jpg'}'"
        repl = f"(window.__MEDIA_MAP__['{key}' + v.id + '.{'mp4' if key == 'clips/' else 'jpg'}'] || {expr})"
        page = page.replace(expr, repl)
    page = page.replace("function errorImg(el){el.style.display='none';el.alt='图片未加载';}",
                        "function errorImg(el){if(window.__MEDIA__&&el.src.indexOf('data:')!==0)"
                        "{el.src=window.__MEDIA__+el.getAttribute('src');return;}"
                        "el.style.display='none';el.alt='图片未加载';}")
    n_expr = page.count("window.__MEDIA_MAP__['")
    print(f"内嵌媒体 {len(media)} 个（缺失 {missing} 个走原路径回退），表达式查表 {n_expr} 处")
    return page


def main(embed: bool = False) -> None:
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
    if embed:
        out = ROOT / "对标拆解与视频提示词_自包含.html"
        out.write_text(_embed_media(page), encoding="utf-8")
        print(f"{out.name}: {out.stat().st_size // 1024} KB 自包含（媒体内嵌）")


if __name__ == "__main__":
    main(embed="--embed" in sys.argv)
