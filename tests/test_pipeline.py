#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流水线回归测试：python3 -m unittest discover tests -v（仓库根目录执行）。

覆盖深度体检以来修复过的全部行为：时长解析、筛选配置化、伪实测清零、
说话人不编造、时间线自洽、首帧 hero、媒体路由（BV 号/Range/穿越）、
merge 语义。改动流水线代码后必须全绿再提交。
"""
import importlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PIPE = REPO / "benchmark-video-reverse" / "scripts" / "pipeline"
sys.path.insert(0, str(PIPE))


class TestDurationParsing(unittest.TestCase):
    """P2: 00:MM 死正则 → mm:ss / h:mm:ss / 1:05 全认。"""

    def test_parsing(self):
        import collector
        self.assertEqual(collector._dur_seconds("00:12"), 12)
        self.assertEqual(collector._dur_seconds("1:05"), 65)   # 旧正则判 0 的坑
        self.assertEqual(collector._dur_seconds("1:02:03"), 3723)
        self.assertEqual(collector._dur_seconds(""), 0)


class TestTargetFilter(unittest.TestCase):
    """P2: 筛选口径配置化，换对标账号不再静默 0 条。"""

    CARDS = [
        {"title": "随便标题", "duration_label": "00:11", "id": "7712345678901234567", "plays": 1},
        {"title": "咕嘎测试", "duration_label": "00:12", "id": "7712345678901234568", "plays": 2},
        {"title": "咕嘎长片", "duration_label": "1:05", "id": "7712345678901234569", "plays": 3},
    ]

    def setUp(self):
        for k in ("BENCHMARK_KEYWORDS", "BENCHMARK_ID_PREFIX", "BENCHMARK_DUR_MIN", "BENCHMARK_DUR_MAX"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.setUp()

    def _reload(self):
        import collector
        return importlib.reload(collector)

    def test_defaults(self):
        c = self._reload()
        got = c.target_filter(self.CARDS)
        self.assertEqual([x["title"] for x in got], ["咕嘎测试"])  # 关键词+时长窗

    def test_empty_keywords_unlimited(self):
        os.environ["BENCHMARK_KEYWORDS"] = ""
        c = self._reload()
        got = c.target_filter(self.CARDS)
        self.assertEqual([x["title"] for x in got], ["咕嘎测试", "随便标题"])  # 按 plays 降序

    def test_dur_window_env(self):
        os.environ["BENCHMARK_KEYWORDS"] = ""
        os.environ["BENCHMARK_DUR_MAX"] = "100"
        c = self._reload()
        self.assertTrue(any(x["title"] == "咕嘎长片" for x in c.target_filter(self.CARDS)))

    def test_prefix_env(self):
        os.environ["BENCHMARK_KEYWORDS"] = ""
        os.environ["BENCHMARK_ID_PREFIX"] = ""
        c = self._reload()
        self.assertTrue(c.target_filter([dict(self.CARDS[0], id="123")]))


class TestAnalyzerNoFabrication(unittest.TestCase):
    """P0/P3: 最小 dataset 不崩；机制层无伪实测、无示例污染、统计现算。"""

    DS = {
        "account": "测试账号",
        "videos": [
            {"id": "BV1test00001", "title": "测试A #话题X", "clean_title": "测试A",
             "url": "https://example.com/1", "duration": 12.0, "width": 720, "height": 1280, "fps": 30},
            {"id": "BV1test00002", "title": "测试B", "clean_title": "测试B",
             "url": "https://example.com/2", "duration": 28.0, "width": 720, "height": 1280, "fps": 30},
        ],
    }

    def test_build_minimal_dataset(self):
        import analyzer
        res = analyzer.build(json.loads(json.dumps(self.DS)), write_svml=False)
        self.assertEqual(len(res["videos"]), 2)
        for v in res["videos"]:
            self.assertTrue(v["seedance_prompt"])
            self.assertTrue(v["seedance_prompt_strict"])

    def test_mechanisms_from_videos_not_stats(self):
        import analyzer
        res = analyzer.build(json.loads(json.dumps(self.DS)), write_svml=False)
        blob = json.dumps(res["mechanisms"], ensure_ascii=False)
        self.assertNotIn("0/0 条", blob)          # stats 缺失也要有分母
        self.assertNotIn("Nones", blob)
        self.assertIn("/2 条落在", blob)                    # 分母 = len(videos) 现算
        self.assertIn("均值 20.0", blob)                    # 均值现算 (12+28)/2
        self.assertIn("2 条离群：12.0s、28.0s", blob)        # 离群逐个列出

    def test_no_example_show_contamination(self):
        import analyzer
        res = analyzer.build(json.loads(json.dumps(self.DS)), write_svml=False)
        blob = json.dumps(res["mechanisms"], ensure_ascii=False)
        for bad in ("企鹅装", "恐龙头套", "快餐柜台", "13.4 / 15.7s", "火车站快餐", "咕咕嘎嘎叫声"):
            self.assertNotIn(bad, blob)

    def test_no_contamination_any_layer(self):
        """整份结果任何字段都不得泄漏示例剧设定（DEFAULT_ROLES/红线/SVML exclude）。"""
        import analyzer
        res = analyzer.build(json.loads(json.dumps(self.DS)), write_svml=False)
        blob = json.dumps(res, ensure_ascii=False)
        for bad in ("企鹅装", "恐龙头套", "咕咕嘎嘎", "黑白女管理员", "耍赖方"):
            self.assertNotIn(bad, blob)


class TestSeedancePrompts(unittest.TestCase):
    """说话人不编造 / 时间线自洽 / 首帧 hero 三态。"""

    V = {"id": "BV1x", "title": "测试", "clean_title": "测试", "duration": 27.2,
         "width": 720, "height": 1280, "fps": 30}
    HN = {
        "scene": "测试场景", "roles": "角色甲；角色乙", "props": "道具",
        "subtitles": [{"t": "1.0s", "text": "你好"}],
        "beats": [
            {"from": "0.0s", "to": "2.5s", "action": "甲进门", "lines": [{"who": "角色甲", "text": "你好"}], "camera": "固定"},
            {"from": "2.5s", "to": "5.0s", "action": "乙回头笑", "lines": [{"who": "角色乙", "text": "来了"}], "camera": "固定"},
        ],
        "cuts": ["2.5s"], "ending": "最后一格两人定格", "hook": "乙回头笑场",
    }

    def test_speaker_no_fabrication(self):
        import seedance_prompt as sp
        self.assertEqual(sp._speaker(""), "画面角色")            # 空主体不编造
        self.assertEqual(sp._speaker("拍摄者（手机持有者）"), "画面角色")  # 错标主体回退，不冒充说话
        self.assertEqual(sp._speaker("店员在画外"), "画外音")      # 画外统一
        self.assertEqual(sp._speaker("角色甲"), "角色甲")          # 正常主体保留
        blob = sp.build_strict_from_half(dict(self.V), json.loads(json.dumps(self.HN)))
        self.assertNotIn("企鹅娃娃", blob)
        self.assertNotIn("恐龙娃娃", blob)
        self.assertNotIn("待定", blob)

    def test_archive_timeline_consistent(self):
        import seedance_prompt as sp
        archive = sp.build_from_half(dict(self.V), json.loads(json.dumps(self.HN)))
        secs = float(re.search(r"生成参数：时长 (\d+)s", archive).group(1))
        self.assertEqual(secs, 15)  # 27.2s → 15s 封顶
        marks = re.findall(r"(\d+\.\d+)s?\s*[–-]\s*(\d+\.\d+)s", archive)
        self.assertTrue(marks, "TIMELINE 应含时间码区间")
        for a, b in marks:
            self.assertLess(float(a), float(b))
            self.assertLess(float(b), 27.2 + 0.1, "TIMELINE 为原片实测时间码，不得超出原片时长")
        self.assertIn("TIMELINE 为原片实测时间码", archive)
        self.assertIn("原片 27.2s → 生成 15s", archive)  # 压缩标注

    def test_first_frame_modes(self):
        import seedance_prompt as sp
        hn = json.loads(json.dumps(self.HN))
        default = sp.build_from_half(dict(self.V), hn)
        self.assertIn("@图片1 为原片首帧", default)
        best = sp.build_from_half(dict(self.V), hn, first_frame="best")
        m = re.search(r"@图片1 为原片 (\d+\.?\d*)s 最强一格截帧（爆点直给）", best)
        self.assertIsNotNone(m, "best 模式应给出最强一格时间码")
        os.environ["BENCHMARK_FIRST_FRAME"] = "best"
        try:
            tag = sp.build_strict_from_half(dict(self.V), hn)
            self.assertIn("@图片1（原片最强一格截帧） 作为首帧", tag)  # 投喂/严格链无时间戳
        finally:
            del os.environ["BENCHMARK_FIRST_FRAME"]
        self.assertGreater(sp._hero_t(hn, "best"), 0)  # hook 重合度定位

    def test_hero_fallback_when_no_hook(self):
        import seedance_prompt as sp
        hn = json.loads(json.dumps(self.HN))
        hn["hook"] = ""
        self.assertIsNone(sp._hero_t(hn, "best"))  # 无 hook 不瞎指


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestAppRoutes(unittest.TestCase):
    """媒体路由回归：BV 字母 ID、Range 尾缀、路径穿越（P0/P1 修复）。"""

    @classmethod
    def setUpClass(cls):
        import shutil
        import tempfile
        cls.ws = Path(tempfile.mkdtemp(prefix="bvr_test_"))
        shutil.copytree(PIPE.parent / "static", cls.ws / "server" / "static")
        for f in PIPE.glob("*.py"):
            (cls.ws / "server").mkdir(parents=True, exist_ok=True)
            shutil.copy(f, cls.ws / "server" / f.name)
        ev = cls.ws / "references" / "evidence"
        (ev / "clips").mkdir(parents=True)
        (ev / "grids").mkdir()
        (ev / "grids_half").mkdir()
        (ev / "thumbs").mkdir()
        vid = "BV1test00001"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=320x240:d=2",
                        "-pix_fmt", "yuv420p", str(ev / "clips" / f"{vid}.mp4")], check=True)
        for sub in ("grids", "grids_half", "thumbs"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=blue:s=320x240:d=1",
                            "-frames:v", "1", str(ev / sub / f"{vid}.jpg")], check=True)
        (ev / "dataset.json").write_text(json.dumps({
            "account": "测试", "generated_at": "2026-11-30",
            "videos": [{"id": vid, "title": "测试", "clean_title": "测试", "url": "https://e.com/1",
                        "duration": 2.0, "width": 320, "height": 240, "fps": 30}],
        }, ensure_ascii=False), encoding="utf-8")
        cls.port = _free_port()
        cls.proc = subprocess.Popen(
            [sys.executable, str(cls.ws / "server" / "app.py"), "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=str(cls.ws), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/dataset", timeout=1)
                break
            except Exception:
                time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill()
        import shutil
        shutil.rmtree(cls.ws, ignore_errors=True)

    def _get(self, path, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers or {})
        try:
            r = urllib.request.urlopen(req, timeout=5)
            return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_dataset_api(self):
        st, _, body = self._get("/api/dataset")
        self.assertEqual(st, 200)
        self.assertIn("BV1test00001", body.decode("utf-8"))

    def test_media_bv_id_route(self):
        st, hdr, body = self._get("/media/clips/BV1test00001.mp4")
        self.assertEqual(st, 200, "字母 ID 必须可路由（\\d+ 回归）")
        self.assertGreater(len(body), 100)

    def test_range_tail(self):
        st, hdr, body = self._get("/media/clips/BV1test00001.mp4", {"Range": "bytes=-500"})
        self.assertIn(st, (200, 206))
        self.assertEqual(len(body), min(500, int(hdr.get("Content-Length", 500))))

    def test_range_invalid_416(self):
        st, _, _ = self._get("/media/clips/BV1test00001.mp4", {"Range": "bytes=100-50"})
        self.assertEqual(st, 416)

    def test_traversal_blocked(self):
        st, _, _ = self._get("/static/../server/app.py")
        self.assertIn(st, (403, 404))
        st2, _, _ = self._get("/media/clips/../../dataset.json")
        self.assertIn(st2, (403, 404))

    def test_static_served(self):
        st, _, body = self._get("/static/style.css")
        self.assertEqual(st, 200)
        self.assertGreater(len(body), 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
