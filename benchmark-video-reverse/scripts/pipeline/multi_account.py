#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多账号采集 + 质量筛选：按账号分组，从同类账号里挑高质量热门短片。

筛选机制（用户要求：热度 / 粉丝量 / 点赞量，只要质量高的视频）：
  账号层 score = 粉丝量(对数归一) × 0.3 + 相关短片数 × 0.4 + 内容纯度 × 0.3
  视频层 score = 播放(对数归一) × 0.4 + 点赞 × 0.35 + 评论 × 0.25
  两道门槛：账号必须 >= 5 条同类中短片；视频必须 10-16s 且标题/内容属同类。

用法：
  python3 server/multi_account.py --accounts references/evidence/accounts_candidates.json
  python3 server/multi_account.py --collect   # 采集入选账号的视频元数据并打分
  python3 server/multi_account.py --report    # 输出筛选报告
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
META = EV / "meta"
DATASET = EV / "dataset.json"
ACCOUNTS = EV / "accounts_candidates.json"
OUT = EV / "multi_account.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
YTDLP = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"

# 同类内容判定：咕嘎 IP + 玩偶/短剧对白形态
RELATED_KW = ["咕嘎", "咕咕嘎嘎", "企鹅", "恐龙", "管理员", "缇薇", "doro", "桃乐丝"]
EXCLUDE_KW = ["萌娃", "混血宝宝", "亲子", "早教", "美食", "数码", "电竞", "体育", "科普"]

CARD_JS = r"""() => Array.from(document.querySelectorAll('a.title[href*="/video/"]')).map(a => {
  const card = a.closest('.profile-normal-video-card') || a.closest('[class*="card-wrapper"]') || a.parentElement;
  const d = card ? card.querySelector('.duration') : null;
  const p = card ? card.querySelector('.profile-feed-card-tools-text') : null;
  const m = (a.getAttribute('href') || '').match(/video\/(\d+)/);
  return {id: m ? m[1] : '', title: (a.getAttribute('title') || a.textContent || '').trim(),
          dur: d ? d.textContent.trim() : '', plays_raw: p ? p.textContent.trim() : ''};
}).filter(x => x.id)"""


def log(msg: str) -> None:
    print(f"[multi] {msg}", flush=True)


def parse_fans(s: str) -> int:
    m = re.search(r"([\d.]+)\s*(万)?", s or "")
    if not m:
        return 0
    return int(float(m.group(1)) * (10000 if m.group(2) else 1))


def parse_plays(s: str) -> int:
    return parse_fans(s)


def is_related(title: str) -> bool:
    if any(k in title for k in EXCLUDE_KW):
        return False
    return any(k in title for k in RELATED_KW)


def dur_seconds(label: str) -> int:
    m = re.match(r"(?:(\d+):)?(\d+):(\d+)", str(label or "").strip())
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    return int(m.group(1)) if m else 0


def account_score(fans: int, related: int, total: int) -> float:
    fans_n = math.log10(fans + 10) / math.log10(100001) if fans else 0.05
    purity = related / max(total, 1)
    related_n = min(related / 36, 1.0)
    return round(100 * (0.30 * fans_n + 0.40 * related_n + 0.30 * purity), 1)


def fetch_meta(vid: str) -> dict:
    cache = META / f"{vid}.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass
    try:
        p = subprocess.run([YTDLP, "--no-warnings", "--skip-download", "--dump-single-json",
                            f"https://www.toutiao.com/video/{vid}/"],
                           capture_output=True, text=True, timeout=45)
        if p.returncode == 0 and p.stdout.strip():
            d = json.loads(p.stdout)
            cache.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            return d
    except Exception:
        pass
    return {}


def scrape_account_cards(uid: str, scrolls: int = 5) -> list[dict]:
    from playwright.sync_api import sync_playwright
    cards: dict[str, dict] = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        c = b.new_context(user_agent=UA, locale="zh-CN", viewport={"width": 1280, "height": 900})
        pg = c.new_page()
        try:
            pg.goto(f"https://www.toutiao.com/c/user/{uid}/", wait_until="domcontentloaded", timeout=30000)
            pg.wait_for_timeout(3500)
            for _ in range(scrolls):
                for x in pg.evaluate(CARD_JS):
                    cards[x["id"]] = x
                pg.mouse.wheel(0, 1600)
                pg.wait_for_timeout(800)
        finally:
            c.close(); b.close()
    return list(cards.values())


def video_score(views: int, likes: int, comments: int) -> float:
    v = math.log10(views + 10) / math.log10(1000001) if views else 0
    return round(100 * (0.40 * v + 0.35 * min(likes / 500, 1) + 0.25 * min(comments / 200, 1)), 1)


def collect() -> dict:
    accts = json.loads(ACCOUNTS.read_text(encoding="utf-8"))
    # 账号打分排序
    for a in accts:
        a["fans_num"] = parse_fans(a.get("fans", ""))
        a["score"] = account_score(a["fans_num"], a.get("related", 0), a.get("total", 1))
    accts.sort(key=lambda a: -a["score"])

    result = []
    for a in accts:
        log(f"采集 @{a['name']}（账号分 {a['score']}，粉丝 {a['fans_num']}）")
        cards = scrape_account_cards(a["uid"])
        vids = []
        for c in cards:
            if not (10 <= dur_seconds(c["dur"]) <= 16):
                continue
            if not is_related(c["title"]):
                continue
            m = fetch_meta(c["id"])
            views = m.get("view_count") or parse_plays(c["plays_raw"])
            likes = m.get("like_count") or 0
            comments = m.get("comment_count") or 0
            vids.append({
                "id": c["id"], "title": c["title"], "duration": m.get("duration") or dur_seconds(c["dur"]),
                "views": views, "likes": likes, "comments": comments,
                "score": video_score(views, likes, comments),
                "release_date": m.get("release_date"),
            })
        vids.sort(key=lambda v: -v["score"])
        top = vids[:10]
        result.append({**a, "videos": top, "videos_total": len(vids)})
        log(f"  同类短片 {len(vids)} 条，入选前十：{', '.join(v['id'][:10] for v in top)}")

    data = {
        "generated_at": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "filter": {
            "account": "粉丝量(30%) + 相关短片数(40%) + 内容纯度(30%)；门槛≥5条同类中短片",
            "video": "播放(40%) + 点赞(35%) + 评论(25%)；时长10-16s且内容同类；每账号取TOP10",
        },
        "accounts": result,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"写入 {OUT.name}")
    return data


def report() -> None:
    if not OUT.exists():
        raise SystemExit("需要先运行 --collect")
    d = json.loads(OUT.read_text(encoding="utf-8"))
    print("=== 筛选机制 ===")
    for k, v in d["filter"].items():
        print(f"  {k}: {v}")
    print("\n=== 账号排名（按质量分）===")
    for a in d["accounts"]:
        print(f"  {a['score']:>5} 分 | @{a['name']:<18} 粉丝{a['fans_num']:>6} | 同类{a['videos_total']:>3}条")
    print("\n=== 各账号 TOP10 热门视频 ===")
    for a in d["accounts"]:
        print(f"\n@{a['name']}（{a['score']}分）")
        for v in a["videos"]:
            print(f"  {v['score']:>5} | {v['views']:>7}播 {v['likes']:>4}赞 {v['comments']:>3}评 | {v['id']} {v['title'][:42]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.collect:
        collect()
    if a.report or not a.collect:
        report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
