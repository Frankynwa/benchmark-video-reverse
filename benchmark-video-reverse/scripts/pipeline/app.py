#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地后端服务：对标视频拆解工作台
================================
所有「扒视频」逻辑都在 server/collector.py，前端只发请求、只渲染。

启动（用带 Playwright 的解释器，才能触发后端采集）：
  python3 server/app.py --port 8777
打开：http://127.0.0.1:8777

API：
  GET  /api/dataset          全量数据（实测 + 逆向提示词 + 爆点）
  GET  /api/status           服务与证据目录状态
  GET  /api/collect/status   后端采集任务进度
  POST /api/collect          {limit, scrolls} 触发后端重新扒视频（异步）
  GET  /api/export/md        导出全部提示词 Markdown
  GET  /media/clips/<id>.mp4 视频（支持 Range，可拖动进度）
  GET  /media/grids/<id>.jpg 逐秒网格图
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import mimetypes
import re
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyzer  # noqa: E402
import collector  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
EV = collector.EV
DATASET = collector.DATASET
ANALYSIS = analyzer.ANALYSIS

STATE_LOCK = threading.Lock()
COLLECT_STATE: dict = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "log": [],
    "result": None,
    "error": None,
}


class LogWriter(io.TextIOBase):
    def write(self, s: str) -> int:
        s = s.rstrip()
        if not s:
            return len(s)
        with STATE_LOCK:
            COLLECT_STATE["log"].append(s)
            if len(COLLECT_STATE["log"]) > 400:
                COLLECT_STATE["log"] = COLLECT_STATE["log"][-400:]
        print(s, flush=True)
        return len(s)


def collect_worker(limit: int, scrolls: int) -> None:
    try:
        with STATE_LOCK:
            COLLECT_STATE.update({"running": True, "started_at": now(),
                                  "finished_at": None, "log": [], "result": None, "error": None})
        with contextlib.redirect_stdout(LogWriter()), contextlib.redirect_stderr(LogWriter()):
            data = collector.build_dataset(limit=limit, scrolls=scrolls)
            result = analyzer.build(data)
            ANALYSIS.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        with STATE_LOCK:
            COLLECT_STATE["result"] = data["stats"]
            COLLECT_STATE["running"] = False
            COLLECT_STATE["finished_at"] = now()
    except Exception as exc:  # noqa: BLE001
        with STATE_LOCK:
            COLLECT_STATE["running"] = False
            COLLECT_STATE["finished_at"] = now()
            COLLECT_STATE["error"] = f"{type(exc).__name__}: {exc}"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


_PAYLOAD_CACHE: dict = {"key": None, "value": None}


def _payload_key():
    return tuple(f.stat().st_mtime if f.exists() else 0
                 for f in (DATASET, EV / "visual_notes_half.json", EV / "visual_notes.json"))


def load_payload() -> dict:
    key = _payload_key()
    if _PAYLOAD_CACHE["key"] == key and _PAYLOAD_CACHE["value"] is not None:
        return _PAYLOAD_CACHE["value"]  # GET 只读：源文件 mtime 未变不重建
    if not DATASET.exists():
        return {"error": "dataset.json 不存在，请先在后端触发一次采集", "videos": [], "stats": {},
                "mechanisms": [], "redlines": [], "levels": []}
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    result = analyzer.build(data, write_svml=False)  # 服务路径无写副作用
    by_id = {a["id"]: a for a in result["videos"]}
    videos = [{**v, "analysis": by_id.get(v["id"], {})} for v in data.get("videos", [])]
    chk = EV / "svml_check.json"
    svml_check = json.loads(chk.read_text(encoding="utf-8")) if chk.exists() else {}
    payload = {
        "generated_at": data.get("generated_at"),
        "source": data.get("source", {}),
        "stats": data.get("stats", {}),
        "scrape_log": data.get("scrape_log", {}),
        "videos": videos,
        "mechanisms": result["mechanisms"],
        "redlines": result["redlines"],
        "levels": result["levels"],
        "svml_check": svml_check,
        "collect": {k: v for k, v in COLLECT_STATE.items() if k != "log"},
    }
    _PAYLOAD_CACHE["key"], _PAYLOAD_CACHE["value"] = key, payload
    return payload


def export_markdown() -> str:
    return analyzer.build_markdown(json.loads(DATASET.read_text(encoding="utf-8")),
                                    write_svml=False)


class Handler(BaseHTTPRequestHandler):
    server_version = "BenchmarkBackend/1.0"

    def log_message(self, fmt: str, *args) -> None:  # 只静音高频轮询端点，其余访问日志进 stdout
        if "/api/collect/status" not in (self.path or ""):
            print(f"{self.address_string()} - {fmt % args}")

    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path, ctype: str | None = None, ranged: bool = True) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        size = path.stat().st_size
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range", "") if ranged else ""
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        if m:
            if m.group(1) == "" and m.group(2):
                start = max(0, size - int(m.group(2)))  # 后缀范围 bytes=-N：末尾 N 字节（RFC 7233）
            else:
                start = int(m.group(1)) if m.group(1) else 0
            end = int(m.group(2)) if (m.group(1) and m.group(2)) else size - 1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            end = min(end, size - 1)
            length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
        else:
            start, length = 0, size
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        with path.open("rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(256 * 1024, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                left -= len(chunk)

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        p = u.path
        try:
            if p in ("/", "/index.html"):
                self._file(STATIC / "index.html", "text/html; charset=utf-8", ranged=False)
            elif p.startswith("/static/"):
                name = p[len("/static/"):]
                target = (STATIC / name).resolve()
                if ":" in name or ".." in name or not target.is_relative_to(STATIC.resolve()):
                    self.send_error(403)  # 盘符锚点/穿越一律拒绝
                else:
                    self._file(target, ranged=False)
            elif p.startswith("/media/clips/") and re.fullmatch(r"/media/clips/[A-Za-z0-9_-]+\.mp4", p):
                self._file(EV / "clips" / Path(p).name, "video/mp4")
            elif p.startswith("/media/grids/") and re.fullmatch(r"/media/grids/[A-Za-z0-9_-]+\.jpg", p):
                self._file(EV / "grids" / Path(p).name, "image/jpeg", ranged=False)
            elif p.startswith("/media/thumbs/") and re.fullmatch(r"/media/thumbs/[A-Za-z0-9_-]+\.jpg", p):
                self._file(EV / "thumbs" / Path(p).name, "image/jpeg", ranged=False)
            elif p == "/api/dataset":
                self._json(load_payload())
            elif p == "/api/status":
                self._json({
                    "service": "running", "time": now(),
                    "dataset_exists": DATASET.exists(),
                    "dataset_mtime": datetime.fromtimestamp(DATASET.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S") if DATASET.exists() else None,
                    "clips": len(list((EV / "clips").glob("*.mp4"))),
                    "grids": len(list((EV / "grids").glob("*.jpg"))),
                    "meta": len(list((EV / "meta").glob("*.json"))),
                    "collect": {k: v for k, v in COLLECT_STATE.items() if k != "log"},
                })
            elif p == "/api/collect/status":
                with STATE_LOCK:
                    self._json(dict(COLLECT_STATE))
            elif p == "/api/export/md":
                body = export_markdown().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="benchmark_prompts.md"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/collect":
            self.send_error(404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        with STATE_LOCK:
            running = COLLECT_STATE["running"]
        if running:
            self._json({"started": False, "reason": "已有采集任务在跑"})
            return
        limit = max(1, min(int(body.get("limit", 24)), 80))
        scrolls = max(1, min(int(body.get("scrolls", 8)), 40))
        t = threading.Thread(target=collect_worker, args=(limit, scrolls), daemon=True)
        t.start()
        self._json({"started": True, "limit": limit, "scrolls": scrolls, "poll": "/api/collect/status"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"后端已启动：http://{args.host}:{args.port}", flush=True)
    print(f"证据目录：{EV}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
