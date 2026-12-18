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
        self.assertEqual(sp._speaker("画外男声（拍摄者）"), "画外音")  # 场外男声确有台词，不能被吞成画面角色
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


class TestTimecodeScrub(unittest.TestCase):
    """投喂版契约：绝对时间码及其剥除残渣一律不能出现在 strict 提示词里。"""

    def _scrub(self, s):
        import seedance_prompt as sp
        return sp.scrub_timecodes(s)

    def test_range_and_point(self):
        self.assertEqual(self._scrub("从乌云坠落（24.0–25.5s）；切山门（26.0s）"), "从乌云坠落；切山门")
        self.assertEqual(self._scrub("0.0s–3.0s 客机飞行"), " 客机飞行")

    def test_leftover_fragments(self):
        # 区间右端先被剥掉、只剩左端数字的括号
        self.assertEqual(self._scrub("坠落（24.0–）；切山门（27.0–）"), "坠落；切山门")
        # 括号内只剩「起」
        self.assertEqual(self._scrub("露出短粗绿手臂（6.5s起）"), "露出短粗绿手臂")
        # 剥完留下的孤立「起」不能进提示词
        self.assertNotIn("起", self._scrub("34.5s起双手持剑"))
        self.assertEqual(self._scrub("34.5s起双手持剑"), "双手持剑")
        self.assertEqual(self._scrub("大特写，5.5s起张嘴说话"), "大特写，张嘴说话")

    def test_no_false_positive_on_real_numbers(self):
        # 真实数量/价签不能被当成时间码剥掉
        self.assertEqual(self._scrub("一头牛500魔石"), "一头牛500魔石")
        self.assertEqual(self._scrub("摊位前有2-3只小妖"), "摊位前有2-3只小妖")

    def test_strict_prompt_has_no_timestamp(self):
        import seedance_prompt as sp
        hn = {
            "scene": "测试场景", "roles": "角色甲", "props": "道具",
            "subtitles": [{"t": "1.0s", "text": "你好"}],
            "beats": [{"from": "0.0s", "to": "2.5s", "action": "甲进门（0.0s–2.5s）后转身（2.5s起）",
                       "lines": [{"who": "角色甲", "text": "你好"}], "camera": "2.5s 固定"}],
            "cuts": ["2.5s"], "ending": "定格", "hook": "甲进门转身",
        }
        blob = sp.build_strict_from_half(
            {"id": "BV1ts", "title": "t", "clean_title": "t", "duration": 12.0,
             "width": 720, "height": 1280, "fps": 30}, hn)
        self.assertIsNone(re.search(r"[0-9]+(?:\.[0-9]+)?\s*s", blob), "strict 版不得含时间码")
        self.assertNotIn("（起）", blob)
        self.assertNotIn("（）", blob)
        self.assertFalse(re.search(r"(^|[，。；、])起", blob), "不得留下孤立「起」")


class TestPseudoMeasurement(unittest.TestCase):
    """未实测的 cuts/silences 必须写「未实测」，不能印成 0（伪实测）。"""

    def test_measure_line_unmeasured(self):
        import analyzer
        v = {"id": "BV1nm", "duration": 30.0, "cuts": None, "silences": None}
        line = analyzer.measure_line(v)
        self.assertIn("未实测", line)
        self.assertIn("播放未采集", line)
        self.assertNotIn("硬切 0 处", line)
        self.assertNotIn("静音 0 段", line)

    def test_measure_line_measured(self):
        import analyzer
        v = {"id": "BV1ms", "duration": 30.0, "view_count": 1234, "like_count": 56,
             "comment_count": 7, "cuts": {"0.25": [1.0, 2.0]}, "silences": []}
        line = analyzer.measure_line(v)
        self.assertIn("硬切 2 处", line)
        self.assertIn("静音 0 段", line)   # 真测过的 0 才是 0
        self.assertIn("1234 播放", line)


    def test_measure_line_cut_mismatch(self):
        """ffmpeg 漏检但逐格识读到切点时，不能只印「硬切 0 处」（同文档自相矛盾）。"""
        import analyzer
        v = {"id": "BV1mm", "duration": 12.0, "view_count": None,
             "cuts": {"0.25": []}, "silences": []}
        line = analyzer.measure_line(v, hn={"cuts": ["1.5s", "4.4s", "8.4s"]})
        self.assertNotIn("硬切 0 处", line)
        self.assertIn("逐格识读 3 处", line)


class TestMarkdownTotals(unittest.TestCase):
    """表头合计播放必须从 videos 现算，不能读采集期 stats 快照（手动片源恒 0）。"""

    def _md(self, videos):
        import analyzer
        return analyzer.build_markdown({"account": "x", "videos": videos}, write_svml=False)

    def test_computed_from_videos(self):
        md = self._md([{"id": "a", "title": "a", "clean_title": "a", "duration": 12.0,
                        "view_count": 3_000_000},
                       {"id": "b", "title": "b", "clean_title": "b", "duration": 12.0,
                        "view_count": 1_000_000}])
        self.assertIn("合计 400.0 万播放", md)
        self.assertNotIn("合计 0.0 万播放", md)

    def test_unmeasured_views(self):
        md = self._md([{"id": "a", "title": "a", "clean_title": "a", "duration": 12.0,
                        "view_count": None}])
        self.assertIn("播放量未采集", md)
        self.assertIn("未采集 |", md)      # 表格单元格也不能印 0


if __name__ == "__main__":
    unittest.main(verbosity=2)

class TestIpLayer(unittest.TestCase):
    """角色 IP 层：外观名不算命名，IP 句与话题都要能落进产物。"""

    def setUp(self):
        import seedance_prompt as sp
        self.sp = sp

    def test_appearance_only_detected(self):
        for weak in ("黑企鹅", "绿企鹅", "黑白企鹅（金链）", "企鹅娃娃", "灰色恐龙娃娃"):
            self.assertTrue(self.sp.is_appearance_only(weak), weak)

    def test_real_names_pass(self):
        for ok in ("咕咕嘎嘎（黑企鹅金链）", "花斑小牛（呆子）", "大帝（黑白企鹅+墨镜）"):
            self.assertFalse(self.sp.is_appearance_only(ok), ok)

    def test_ip_line_skips_unresolved(self):
        self.assertEqual(self.sp.ip_line({"ip": ""}), "")
        self.assertEqual(self.sp.ip_line({"ip": "未溯源"}), "")

    def test_ip_line_renders(self):
        out = self.sp.ip_line({"ip": "咕咕嘎嘎 = 终末地女管理员企鹅塑；金链=cos 大帝装老板"})
        self.assertIn("咕咕嘎嘎", out)
        self.assertIn("角色身份", out)

    def test_publish_topics_hash_prefix(self):
        out = self.sp.publish_topics({"tags": []}, {"topics": ["咕咕嘎嘎", "#明日方舟终末地"]})
        self.assertIn("#咕咕嘎嘎", out)
        self.assertIn("#明日方舟终末地", out)
        self.assertEqual(out.count("#明日方舟终末地"), 1)

    def test_publish_topics_falls_back_to_dataset(self):
        out = self.sp.publish_topics({"tags": ["搞笑"]}, {})
        self.assertIn("#搞笑", out)

class TestH3Rest(unittest.TestCase):
    """H3 直连脚本：价格表与 payload 形状（直连 API 的两处硬约束）。"""

    def setUp(self):
        import h3_rest as h
        self.h = h

    def test_estimate_matches_public_price(self):
        self.assertAlmostEqual(self.h.estimate("MiniMax-H3", "768P", 12), 0.96, places=4)
        self.assertAlmostEqual(self.h.estimate("MiniMax-H3", "2K", 12), 1.56, places=4)
        self.assertAlmostEqual(self.h.estimate("MiniMax-H3-Lite", "768P", 12), 0.48, places=4)

    def test_unknown_combo_refuses_instead_of_guessing(self):
        with self.assertRaises(SystemExit):
            self.h.estimate("MiniMax-H3-Lite", "2K", 12)   # Lite 不支持 2K

    def test_image_mode_never_sends_ratio(self):
        p = self.h.build_payload("x", "data:image/jpeg;base64,AAA", "MiniMax-H3", "768P", 12, True)
        self.assertNotIn("ratio", p)          # 图生视频比例由首帧决定，显式传会被拒
        img = [c for c in p["content"] if c["type"] == "image_url"][0]
        self.assertEqual(img["role"], "first_frame")

    def test_text_mode_sends_ratio(self):
        p = self.h.build_payload("x", None, "MiniMax-H3", "768P", 12, False)
        self.assertEqual(p["ratio"], "9:16")
        self.assertEqual(p["duration"], 12)
        self.assertIs(p["generate_audio"], False)

class TestPromptDialectGuard(unittest.TestCase):
    """check_deliverable 第 6 项：投喂版缺方言骨架 = 绕过生成器手写。"""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "check_deliverable",
            REPO / "benchmark-video-reverse" / "scripts" / "check_deliverable.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.cd = m

    def test_generator_output_passes(self):
        ok = ("@图片1 作为首帧（人物 @图片1、场景 @图片1）。场景：街边炸鸡摊。"
              "镜头1：固定机位中景。镜头2：硬切近景。"
              "{企鹅摊主用中文说：“八百一个”}")
        self.assertEqual(self.cd.prompt_dialect_fails(ok), [])

    def test_handwritten_bare_dialogue_fails(self):
        bad = "@图片1 作为首帧。镜头1：固定机位中景。{猜猜我吃哪个} {先递名片}"
        fails = self.cd.prompt_dialect_fails(bad)
        self.assertTrue(any("用中文说" in f for f in fails), fails)

    def test_shot_label_missing_fails(self):
        bad = "@图片1 作为首帧。Shot 1：固定机位中景。{企鹅用中文说：“好”}"
        fails = self.cd.prompt_dialect_fails(bad)
        self.assertTrue(any("镜头序号" in f for f in fails), fails)

    def test_prose_without_first_frame_ignored(self):
        prose = "本片爆点是金砖；台词 {金砖} 出现两次。"
        self.assertEqual(self.cd.prompt_dialect_fails(prose), [])

class TestPromptOptions(unittest.TestCase):
    """生成器侧三个干预开关：原先靠人手改 txt，现在做成可测的纯函数。"""

    def setUp(self):
        import prompt_options as po
        self.po = po

    def test_strip_text_props(self):
        src = "可见道具：表面压印“999.9”字样的金砖、编号“A-12”的箱子"
        out = self.po.strip_text_props(src)
        self.assertNotIn("999.9", out)
        self.assertNotIn("A-12", out)
        self.assertIn("压印数字", out.replace("压印压印", "压印"))
        self.assertIn("金砖", out)

    def test_strip_props_preserves_spoken_numbers_and_letters(self):
        import seedance_prompt as sp
        hn = {"props": "编号“A-12”的箱子", "beats": [
            {"action": "读出编号", "lines": ["A-12", "123", "OK"]}]}
        out = sp.build_strict_from_half({"duration": 5}, hn, strip_text=True)
        self.assertIn("编号数字的箱子", out)
        self.assertEqual(re.findall(r"用中文说：“([^”]*)”", out), ["A-12", "123", "OK"])

    def test_legacy_notes_honor_prompt_options(self):
        from unittest.mock import patch
        import seedance_prompt as sp
        v = {"id": "legacy", "duration": 2, "cuts": {"0.25": [1]}}
        n = {"props": "编号“A-12”的箱子", "subtitle": "开头这句很长、123、好"}
        with patch.object(sp, "half_notes", return_value={}), patch.object(
                sp, "notes", return_value={"legacy": n}):
            original = sp.build_strict(v)
            out = sp.build_all_strict({"videos": [v]}, max_shots=1, strip_text=True, max_cps=2)["legacy"]
        self.assertIn("镜头2：", original)
        self.assertIn("编号“A-12”", original)
        self.assertIn("开头这句很长", original)
        self.assertNotIn("镜头2：", out)
        self.assertNotIn("硬切", out)
        self.assertIn("编号数字的箱子", out)
        self.assertEqual(re.findall(r"用中文说：“([^”]*)”", out), ["123", "好"])

    def test_limit_shots_merges_tail(self):
        src = ("镜头1：固定机位中景；镜头2：硬切近景；镜头3：低机位仰拍；"
               "镜头4：高机位俯拍；镜头俯拍地面，露出运动鞋；开头，第一人称站定。")
        out = self.po.limit_shots(src, 2)
        self.assertEqual(len(re.findall(r"镜头\d+：", out)), 2)
        self.assertIn("后续阶段保持镜头2的机位", out)
        self.assertNotIn("镜头俯拍地面", out)      # 无序号残留机位被清掉
        self.assertIn("开头，第一人称站定", out)    # 正文完整保留

    def test_cap_dialogue_keeps_ending(self):
        src = ("开头，甲说；{顾客用中文说：“第一句台词”} {顾客用中文说：“第二句台词”}"
               " {顾客用中文说：“第三句台词”} {顾客用中文说：“第四句台词”}"
               "结尾；{企鹅用中文说：“巧克力”} {企鹅用中文说：“哎呦”}")
        out = self.po.cap_dialogue(src, 8, 2.0)     # 预算 16 字，全集 24 字
        kept = re.findall(r"用中文说：“([^”]*)”", out)
        self.assertIn("巧克力", kept)               # 结尾两句受保护
        self.assertIn("哎呦", kept)
        self.assertLess(len(kept), 6)

    def test_switches_off_are_noop(self):
        src = "镜头1：中景；{企鹅用中文说：“一”}"
        self.assertEqual(self.po.limit_shots(src, 0), src)
        self.assertEqual(self.po.cap_dialogue(src, 12, 0), src)
