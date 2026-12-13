#!/usr/bin/env python3
"""v3.3 tests: 6th dimension (emotional_flatness), emotion arc, inline compare details, and LLM emotion review."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import unittest
from urllib import error, request

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "skills" / "human-voice" / "scripts"
BENCH_DIR = ROOT / "benchmarks"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit import PRESET_WEIGHTS, analyze_text, get_weights  # noqa: E402
from tools.auto_fixer import parse_emotion_review_json, review_emotion_with_llm  # noqa: E402
from tools.inspector_core import inspect_with_annotations  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402


class TestEmotionDimensionAndWeights(unittest.TestCase):
    def test_preset_weights_sum_to_one_and_include_emotion(self) -> None:
        for preset in ("general", "essay", "social", "tech", "workplace", "academic"):
            w = get_weights(preset)
            self.assertIn("emotional_flatness", w)
            self.assertAlmostEqual(sum(w.values()), 1.0, places=6)
        self.assertGreater(PRESET_WEIGHTS["essay"]["emotional_flatness"], PRESET_WEIGHTS["academic"]["emotional_flatness"])

    def test_catches_performative_emotion_and_forced_uplift(self) -> None:
        zh_fake = (
            "走进老街的那一刻，内心深处泛起涟漪，一种温暖而有力量的感动直击心灵。\n\n"
            "这些平凡人物的故事令人动容，也在不知不觉中传递温度与情绪价值。\n\n"
            "让我们带着微光向阳而生，在岁月的长河里温暖前行，去拥抱未来的无限可能。"
        )
        rep = analyze_text(zh_fake, preset="essay")
        self.assertGreaterEqual(rep["dimensions"]["emotional_flatness"], 55.0)
        self.assertTrue(rep["emotion_flags"])
        joined_flags = " ".join(rep["emotion_flags"])
        self.assertIn("标贴式伪抒情", joined_flags)
        self.assertIn("强行正能量", joined_flags)

        insp = inspect_with_annotations(zh_fake, preset="essay")
        self.assertIn("情感真实度修复要求", insp["fix_prompt"])
        high_sents = [s for s in insp["sentences"] if s["severity"] == "high"]
        self.assertGreaterEqual(len(high_sents), 2)

        en_fake = (
            "Watching the sunrise over the quiet harbor was a deeply moving moment that tugs at the heartstrings.\n\n"
            "It serves as a poignant reminder of our shared humanity and fills us with a profound sense of warmth and hope.\n\n"
            "Moving forward, we must embrace the journey and step forward with hope toward a brighter future."
        )
        rep_en = analyze_text(en_fake, preset="essay")
        self.assertGreaterEqual(rep_en["dimensions"]["emotional_flatness"], 55.0)
        self.assertTrue(rep_en["emotion_flags"])

    def test_academic_cool_objectivity_not_penalized_unless_performative(self) -> None:
        cool_acad = (
            "在消融实验中，我们将主干网络的残差通道数从 256 降至 128，并在 1,200 张焊缝样本上验证收敛稳定性。"
            "实验结果表明，验证集 F1 分数由 0.842 提升至 0.879，推理延迟降低 14.3 ms。"
        )
        rep_cool = analyze_text(cool_acad, preset="academic")
        self.assertEqual(rep_cool["dimensions"]["emotional_flatness"], 0.0)

        melodramatic_acad = (
            "这项突破性的实验结果令人动容，直击心灵，为工业检测领域注入温暖而有力的微光。"
            "它让我们热泪盈眶地看到，只要心怀希望，算法终将治愈一切工程难题。"
        )
        rep_bad = analyze_text(melodramatic_acad, preset="academic")
        self.assertGreater(rep_bad["dimensions"]["emotional_flatness"], 40.0)

    def test_human_embodied_prose_has_low_emotion_risk_and_valid_arc(self) -> None:
        zh_human = (BENCH_DIR / "human_control_zh.md").read_text(encoding="utf-8")
        rep = analyze_text(zh_human, preset="essay")
        self.assertLessEqual(rep["dimensions"]["emotional_flatness"], 15.0)
        arc = rep["emotion"]["paragraph_arc"]
        self.assertGreaterEqual(len(arc), 3)
        for pt in arc:
            self.assertGreaterEqual(pt["valence"], -1.0)
            self.assertLessEqual(pt["valence"], 1.0)
            self.assertGreaterEqual(pt["intensity"], 0.0)
            self.assertLessEqual(pt["intensity"], 1.0)
            self.assertIn("label", pt)


class TestInlineCompareDetailsAndEmotionAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.opener = request.build_opener(request.ProxyHandler({}))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            self.base_url + path,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_compare_include_details_returns_after_inspection_and_diff(self) -> None:
        before = (BENCH_DIR / "zh_essay_before.md").read_text(encoding="utf-8")
        after = (BENCH_DIR / "zh_essay_after.md").read_text(encoding="utf-8")
        st, data = self._post(
            "/api/compare",
            {"before": before, "after": after, "preset": "essay", "include_details": True},
        )
        self.assertEqual(st, 200)
        self.assertIn("emotional_flatness", data["dimension_deltas"])
        self.assertLess(data["dimension_deltas"]["emotional_flatness"], -20.0)
        self.assertIn("after_inspection", data)
        self.assertIn("fix_prompt", data["after_inspection"])
        self.assertIn("diff", data)
        self.assertTrue(any(d["type"] in ("delete", "insert") for d in data["diff"]))

    def test_emotion_review_endpoint_validation_mock_and_redaction(self) -> None:
        st_empty, _ = self._post("/api/emotion-review", {"text": "   "})
        self.assertEqual(st_empty, 400)

        secret_key = "sk-emo-secret-777"
        mock_reply = {
            "authenticity_score": 84,
            "dominant_tone": "克制自嘲带点疲惫",
            "summary": "细节落在具体动作上，没有空喊抒情。",
            "authentic_moments": ["把旧书架拆散时拧断了一颗生锈螺丝"],
            "hollow_moments": [],
            "rewrite_advice": ["保持末句的克制留白即可"],
        }

        class MockEmoHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                if self.path == "/fail/chat/completions":
                    body = json.dumps({"error": f"bad key {secret_key}"}).encode("utf-8")
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                content = f"```json\n{json.dumps(mock_reply, ensure_ascii=False)}\n```"
                body = json.dumps({"choices": [{"message": {"content": content}}]}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockEmoHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            txt = (BENCH_DIR / "zh_essay_after.md").read_text(encoding="utf-8")
            st_ok, ok_res = self._post(
                "/api/emotion-review",
                {
                    "text": txt,
                    "preset": "essay",
                    "api_base": f"http://127.0.0.1:{srv.server_address[1]}/v1",
                    "api_key": secret_key,
                    "model": "mock-model",
                },
            )
            self.assertEqual(st_ok, 200)
            self.assertEqual(ok_res["review"]["authenticity_score"], 84)
            self.assertEqual(ok_res["review"]["dominant_tone"], "克制自嘲带点疲惫")

            st_fail, fail_res = self._post(
                "/api/emotion-review",
                {
                    "text": txt,
                    "preset": "essay",
                    "api_base": f"http://127.0.0.1:{srv.server_address[1]}/fail",
                    "api_key": secret_key,
                },
            )
            self.assertEqual(st_fail, 502)
            self.assertNotIn(secret_key, fail_res["error"])

            # Direct callable fallback test for noisy non-JSON output
            noisy = review_emotion_with_llm(txt, preset="essay", llm_callable=lambda _m: "无法输出JSON，仅供阅读。")
            self.assertEqual(noisy["review"]["authenticity_score"], 50)
            parsed = parse_emotion_review_json("prefix {\"authenticity_score\": 91, \"dominant_tone\": \"真实\"} suffix")
            self.assertEqual(parsed["authenticity_score"], 91)
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
