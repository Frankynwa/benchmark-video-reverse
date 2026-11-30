#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
后端采集模块（扒视频逻辑全部在这里）
=====================================
前端网页不含任何抓取代码，只消费 /api/* 与 /media/*。

链路：
  1) Playwright 渲染头条账号主页（SPA，curl 拿不到内容）
  2) DOM 提取视频卡片：ID / 标题 / 时长 / 播放量，滚动懒加载
  3) yt-dlp 逐条取精确元数据并下载无水印原始 mp4
  4) ffmpeg / ffprobe 逐帧实测：时长档位、分辨率、场景切点、静音留白、逐秒网格图
  5) 汇总成 references/evidence/dataset.json，供后端 API 读取

边界：只采公开可见内容，不绕过登录 / 付费墙；素材仅作节奏观察，不进生成输入。

独立运行：
  python3 server/collector.py --limit 24
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "references" / "evidence"
CLIPS = EV / "clips"
GRIDS = EV / "grids"
META = EV / "meta"
DATASET = EV / "dataset.json"
for d in (CLIPS, GRIDS, META):
    d.mkdir(parents=True, exist_ok=True)

# 对标账号一律从环境变量读，不在仓库里写死任何账号地址：
#   BENCHMARK_USER_URL  作者主页分享链接或带 token 的 URL
#   BENCHMARK_ACCOUNT   账号显示名（仅用于标注）
USER_URL = os.environ.get("BENCHMARK_USER_URL", "")
ACCOUNT = os.environ.get("BENCHMARK_ACCOUNT", "")


def require_user_url() -> str:
    """采集前校验账号地址。放在函数里而不是模块级：模块级 raise 会让
    任何 import collector 的调用方（含单测与 app.py）直接崩掉。"""
    if not USER_URL:
        raise SystemExit(
            "缺少对标账号：请设置环境变量 BENCHMARK_USER_URL（作者主页链接），"
            "例如 BENCHMARK_USER_URL='https://v.douyin.com/xxxx/' python collector.py"
        )
    return USER_URL
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
FFMPEG = os.environ.get("BENCHMARK_FFMPEG") or shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
FFPROBE = os.environ.get("BENCHMARK_FFPROBE") or shutil.which("ffprobe") or str(Path.home() / ".local/bin/ffprobe")
YTDLP = os.environ.get("BENCHMARK_YTDLP") or shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"

CARD_JS = r"""
() => Array.from(document.querySelectorAll('a.title[href*="/video/"]')).map(a => {
  const card = a.closest('.profile-normal-video-card') || a.closest('[class*="card-wrapper"]') || a.parentElement;
  const d = card ? card.querySelector('.duration') : null;
  const p = card ? card.querySelector('.profile-feed-card-tools-text') : null;
  const m = a.getAttribute('href').match(/\/video\/(\d+)/);
  return {
    id: m ? m[1] : '',
    title: (a.getAttribute('title') || a.textContent || '').trim(),
    duration_label: d ? d.textContent.trim() : '',
    plays_raw: p ? p.textContent.trim() : ''
  };
}).filter(x => x.id)
"""


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# 只收最近 RELEASE_DAYS 天内发布的片（原实现硬编码 "202611" 月份，跨月即静默全丢）。
# 覆盖：BENCHMARK_RELEASE_SINCE=YYYYMMDD 或 BENCHMARK_RELEASE_DAYS=<int>。
RELEASE_SINCE = os.environ.get("BENCHMARK_RELEASE_SINCE") or datetime.fromtimestamp(
    datetime.now().timestamp() - int(os.environ.get("BENCHMARK_RELEASE_DAYS", "30")) * 86400
).strftime("%Y%m%d")


def _released_since(date: str) -> bool:
    """发布日期缺省不过滤；YYYYMMDD 或带横线均可，窗口外返回 False。"""
    dnorm = re.sub(r"\D", "", str(date))[:8]
    return (not dnorm) or dnorm >= RELEASE_SINCE


def run(cmd: list[str], timeout: int = 90) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except Exception as exc:  # noqa: BLE001
        return -2, "", str(exc)


def parse_plays(raw: str) -> int:
    if not raw:
        return 0
    m = re.search(r"([\d.]+)\s*(万)?", raw)
    if not m:
        return 0
    return int(float(m.group(1)) * (10000 if m.group(2) else 1))


def scrape_cards(scrolls: int = 8) -> list[dict]:
    """浏览器渲染账号页，返回去重后的视频卡片。"""
    from playwright.sync_api import sync_playwright

    cards: dict[str, dict] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-features=IsolateOrigins,site-per-process",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=UA,
            locale="zh-CN",
        )
        page = ctx.new_page()
        try:
            page.goto(require_user_url(), wait_until="domcontentloaded", timeout=40000)
            page.wait_for_timeout(6000)
            for i in range(scrolls):
                batch = page.evaluate(CARD_JS)
                for c in batch:
                    cards[c["id"]] = c
                page.mouse.wheel(0, 1600)
                page.wait_for_timeout(1100)
                if i % 3 == 2:
                    log(f"  滚动 {i+1}/{scrolls}，累计 {len(cards)} 张卡片")
        finally:
            ctx.close()
            browser.close()

    out = []
    for c in cards.values():
        c["plays"] = parse_plays(c["plays_raw"])
        c["clean_title"] = re.sub(r"\s*#\S+", "", c["title"]).strip()
        c["url"] = f"https://www.toutiao.com/video/{c['id']}/"
        out.append(c)
    return out


# 筛选口径可配置：原实现把"咕嘎"关键词与 77 ID 前缀写死，换对标账号会静默返回 0 条。
FILTER_KEYWORDS = tuple(k for k in os.environ.get("BENCHMARK_KEYWORDS", "咕嘎,咕咕嘎嘎").split(",") if k)
ID_PREFIX = os.environ.get("BENCHMARK_ID_PREFIX", "77")   # 空字符串 = 不限前缀
DUR_MIN = float(os.environ.get("BENCHMARK_DUR_MIN", "10"))
DUR_MAX = float(os.environ.get("BENCHMARK_DUR_MAX", "15"))


def _dur_seconds(label: str) -> float:
    """时长标签统一解析：mm:ss / h:mm:ss / 1:05 都认（旧 00:MM 正则会把 1:05 判 0）。"""
    m = re.match(r"(?:(\d+):)?(\d+):(\d+)", str(label or "").strip())
    if not m:
        return 0.0
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def target_filter(cards: list[dict]) -> list[dict]:
    """只留目标品类的近期短片：标题含配置关键词、时长在配置区间、ID 前缀匹配。"""
    out = []
    for c in cards:
        if FILTER_KEYWORDS and not any(k in c["title"] for k in FILTER_KEYWORDS):
            continue
        d = _dur_seconds(c.get("duration_label", ""))
        if not (DUR_MIN <= d <= DUR_MAX):
            continue
        if ID_PREFIX and not c["id"].startswith(ID_PREFIX):
            continue
        out.append(c)
    return sorted(out, key=lambda x: -x["plays"])


def fetch_meta(vid: str) -> dict | None:
    cache = META / f"{vid}.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass
    code, out, err = run([YTDLP, "--no-warnings", "--skip-download", "--dump-single-json",
                          f"https://www.toutiao.com/video/{vid}/"], timeout=60)
    if code != 0 or not out.strip():
        return None
    try:
        d = json.loads(out)
    except Exception:
        return None
    cache.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def download_clip(vid: str) -> Path | None:
    dst = CLIPS / f"{vid}.mp4"
    if dst.exists() and dst.stat().st_size > 100_000:
        return dst
    part = CLIPS / f"{vid}.part.mp4"
    code, _, err = run([YTDLP, "-q", "--no-warnings", "--no-progress",
                        "-f", "best[ext=mp4]/best", "-o", str(part),
                        f"https://www.toutiao.com/video/{vid}/"], timeout=120)
    # 原子落位：超时/被杀留下的残片清掉，绝不进缓存当完整片
    if code == 0 and part.exists() and part.stat().st_size > 100_000:
        part.replace(dst)
        return dst
    part.unlink(missing_ok=True)
    return None


def probe(path: Path) -> dict:
    code, out, _ = run([FFPROBE, "-v", "error", "-show_entries",
                        "format=duration,size:stream=width,height,r_frame_rate,codec_name",
                        "-of", "json", str(path)], timeout=40)
    try:
        d = json.loads(out)
    except Exception:
        return {}
    v = next((s for s in d.get("streams", []) if s.get("width")), {})
    fps = v.get("r_frame_rate", "0/1")
    try:
        a, b = fps.split("/")
        fps_val = round(float(a) / float(b), 2)
    except Exception:
        fps_val = 0
    return {
        "duration": round(float(d.get("format", {}).get("duration", 0)), 2),
        "file_size": int(d.get("format", {}).get("size", 0)),
        "width": v.get("width"), "height": v.get("height"), "fps": fps_val,
        "vcodec": v.get("codec_name"),
    }


def scene_cuts(path: Path, threshold: float) -> list[float] | None:
    code, _, err = run([FFMPEG, "-hide_banner", "-i", str(path),
                        "-filter:v", f"select='gt(scene,{threshold})',showinfo",
                        "-f", "null", "-"], timeout=90)
    if code != 0:  # 实测失败 ≠ 检出 0 个切点，返回 None 以示区分
        return None
    return [round(float(x), 2) for x in re.findall(r"pts_time:([0-9.]+)", err)]


def silences(path: Path) -> list[dict] | None:
    code, _, err = run([FFMPEG, "-hide_banner", "-i", str(path),
                        "-af", "silencedetect=noise=-32dB:d=0.25", "-f", "null", "-"], timeout=90)
    if code != 0:  # 实测失败 ≠ 无静音段
        return None
    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", err)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else s
        out.append({"start": round(s, 2), "end": round(e, 2), "duration": round(e - s, 2)})
    return [x for x in out if x["duration"] >= 0.25]


def make_grid(path: Path, vid: str, duration: float) -> str | None:
    dst = GRIDS / f"{vid}.jpg"
    # fps=1 抽帧数是 ceil(duration) 口径且可能多 1 帧，格子容量必须覆盖实际帧数
    n = int(duration) + 2
    if n <= 10:
        cols, rows = 5, 2
    elif n <= 12:
        cols, rows = 4, 3
    elif n <= 15:
        cols, rows = 5, 3
    elif n <= 24:
        cols, rows = 6, 4
    else:
        cols, rows = 7, 4
    code, _, err = run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
                        "-vf", f"fps=1,scale=180:-1,tile={cols}x{rows}:padding=3:margin=3:color=white",
                        "-frames:v", "1", str(dst)], timeout=90)
    return f"grids/{vid}.jpg" if code == 0 and dst.exists() else None


def analyze(vid: str) -> dict:
    path = CLIPS / f"{vid}.mp4"
    if not path.exists():
        return {}
    info = probe(path)
    return {
        **info,
        "grid": make_grid(path, vid, info.get("duration", 12)),
        "cuts": {
            "0.08": scene_cuts(path, 0.08),
            "0.15": scene_cuts(path, 0.15),
            "0.25": scene_cuts(path, 0.25),
        },
        "silences": silences(path),
    }


def build_dataset(limit: int = 24, scrolls: int = 8, skip_scrape: bool = False) -> dict:
    t0 = time.time()
    log("① 浏览器渲染账号主页，提取视频卡片")
    cards = [] if skip_scrape else scrape_cards(scrolls)
    if not cards:
        old = EV / "capture_report.json"
        if old.exists():
            log("  浏览器无结果，回落到已有采集报告的链接")
            d = json.loads(old.read_text(encoding="utf-8"))
            cards = [{"id": re.search(r"/video/(\d+)", h).group(1), "title": "",
                      "duration_label": "", "plays_raw": "", "plays": 0,
                      "clean_title": "", "url": "https://www.toutiao.com" + h}
                     for h in d.get("video_links", []) if re.search(r"/video/(\d+)", h)]
    targets = target_filter(cards)[:limit]
    log(f"② 目标短片 {len(targets)} 条（按播放量排序）")

    # 合并已有 meta（此前已验证过的 12 条），避免重复请求
    known = {p.stem: json.loads(p.read_text(encoding="utf-8"))
             for p in META.glob("*.json")}
    for c in targets:
        c.setdefault("known_meta", c["id"] in known)

    log("③ 并发拉取精确元数据")
    result: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fetch_meta, c["id"]): c for c in targets}
        for f in as_completed(futs):
            c = futs[f]
            try:
                result[c["id"]] = f.result()
            except Exception as exc:  # noqa: BLE001
                result[c["id"]] = None
                log(f"  meta 失败 {c['id']}: {exc}")

    # 用元数据补标题/播放量；去掉发布日期异常的老片
    picked = []
    for c in targets:
        m = result.get(c["id"]) or {}
        if isinstance(m, dict):
            if m.get("title"):
                c["title"] = m["title"]
                c["clean_title"] = re.sub(r"\s*#\S+", "", m["title"]).strip()
            if m.get("view_count"):
                c["plays"] = m["view_count"]
        date = str((m or {}).get("release_date", "")) if isinstance(m, dict) else ""
        if not _released_since(date):
            continue
        picked.append(c)
    log(f"④ 有效目标 {len(picked)} 条，开始下载原始片")

    log("⑤ 并发下载 mp4")
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(download_clip, c["id"]): c["id"] for c in picked}
        for f in as_completed(futs):
            vid = futs[f]
            try:
                ok = f.result()
                log(f"  {'OK ' if ok else 'FAIL'} {vid}")
            except Exception as exc:  # noqa: BLE001
                log(f"  FAIL {vid}: {exc}")

    log("⑥ 并发逐帧实测（切点 / 静音 / 网格图）")
    measured: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(analyze, c["id"]): c["id"] for c in picked}
        for f in as_completed(futs):
            vid = futs[f]
            try:
                measured[vid] = f.result()
            except Exception as exc:  # noqa: BLE001
                measured[vid] = {}
                log(f"  analyze 失败 {vid}: {exc}")

    videos = []
    for c in picked:
        m = result.get(c["id"]) or {}
        a = measured.get(c["id"]) or {}
        if not isinstance(m, dict):
            m = {}
        videos.append({
            "id": c["id"],
            "title": c["title"],
            "clean_title": c["clean_title"] or c["title"],
            "url": c["url"],
            "duration_label": c["duration_label"],
            "plays": c["plays"],
            "duration": m.get("duration") or a.get("duration"),
            "view_count": m.get("view_count") or c["plays"],
            "like_count": m.get("like_count"),
            "comment_count": m.get("comment_count"),
            "release_date": m.get("release_date"),
            "width": m.get("width") or a.get("width"),
            "height": m.get("height") or a.get("height"),
            "fps": m.get("fps") or a.get("fps"),
            "file_size": a.get("file_size"),
            "has_clip": (CLIPS / f"{c['id']}.mp4").exists(),
            "grid": a.get("grid"),
            "cuts": a.get("cuts"),          # None = 未实测/实测失败，区别于实测零
            "silences": a.get("silences"),  # 同上
        })
    videos.sort(key=lambda v: -(v.get("view_count") or 0))

    durations = [v["duration"] for v in videos if v.get("duration")]
    stats = {
        "video_count": len(videos),
        "with_clip": sum(1 for v in videos if v["has_clip"]),
        "with_grid": sum(1 for v in videos if v.get("grid")),
        "total_views": sum(v.get("view_count") or 0 for v in videos),
        "duration_min": round(min(durations), 2) if durations else None,
        "duration_max": round(max(durations), 2) if durations else None,
        "duration_mean": round(sum(durations) / len(durations), 2) if durations else None,
        "duration_tiers": sorted({round(d, 1) for d in durations}),
        "no_hard_cut_025": sum(1 for v in videos if (v.get("cuts") or {}).get("0.25") == []),
        "with_silence": sum(1 for v in videos if v.get("silences")),
    }
    data = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": {
            "account": ACCOUNT,
            "url": USER_URL,
            "method": "Playwright 渲染 SPA → yt-dlp 取原始片 → ffprobe/ffmpeg 逐帧实测",
            "note": "素材仅作节奏观察，不进任何生成输入；不绕过登录与付费墙",
        },
        "stats": stats,
        "videos": videos,
        "scrape_log": {"cards_seen": len(cards), "targets": len(targets),
                       "picked": len(picked), "elapsed_sec": round(time.time() - t0, 1)},
    }
    DATASET.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"⑦ dataset.json 已写入：{len(videos)} 条，耗时 {data['scrape_log']['elapsed_sec']}s")
    return data


def main() -> int:
    require_user_url()
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=24)
    ap.add_argument("--scrolls", type=int, default=8)
    args = ap.parse_args()
    d = build_dataset(limit=args.limit, scrolls=args.scrolls)
    print(json.dumps(d["stats"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
