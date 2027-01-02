"""Session lineage, transparency validation and offline inspection."""
import base64
import io
import json
import shutil
from unittest.mock import patch

from PIL import Image, ImageDraw

from test_openrouter_image import OfflineTests, mod


def cutout(color="blue", size=24):
    image = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(image)
    draw.rectangle((4, 4, 19, 19), fill=color)
    draw.rectangle((8, 8, 12, 12), fill=(0, 0, 0, 0))
    return image


def encoded(image, fmt="PNG"):
    stream = io.BytesIO()
    image.save(stream, format=fmt, lossless=True)
    return stream.getvalue()


def reply(*images, cost=0.01):
    return {"data": [{"b64_json": base64.b64encode(raw).decode()} for raw in images],
            "usage": {"cost": cost}}


class ReviewTests(OfflineTests):
    def test_detects_missing_flat_and_empty_alpha_and_retains_receipts(self):
        for image, error in [(Image.new("RGB", (12, 12)), "missing alpha"),
                             (Image.new("RGBA", (12, 12), "white"), "opaque"),
                             (Image.new("RGBA", (12, 12)), "no visible subject"),
                             (Image.new("RGBA", (12, 12), (1, 2, 3, 88)), "no fully transparent")]:
            with self.subTest(error=error):
                self.api.return_value = reply(encoded(image), cost=0.25)
                with self.assertRaisesRegex(SystemExit, error):
                    self.run_cli("generate", "--out", str(self.out / "cut.png"), "--prompt", "mint",
                                 "--background", "transparent")
                meta = json.loads((self.out / "cut.json").read_text())
                self.assertIn(error, meta["reviews"][0]["errors"][0])
                self.assertEqual(meta["usage"]["cost"], 0.25)
                self.assertTrue((self.out / "cut.png").exists())

    def test_inspect_png_and_webp_without_network(self):
        source = self.root / "blue.webp"
        source.write_bytes(encoded(cutout(), "WEBP"))
        target = self.root / "red.png"
        target.write_bytes(encoded(cutout("red")))
        proof = self.root / "compare.png"
        report = json.loads(self.run_cli("inspect", "--image", str(source), "--compare-to", str(target),
                                         "--preview", str(proof), "--require-transparent"))
        self.assertEqual(report["format"], "WEBP")
        self.assertEqual(report["alpha"]["foreground_bbox"], [4, 4, 20, 20])
        self.assertEqual(report["alpha"]["enclosed_clear_ratio_estimate"], 25/576)
        self.assertFalse(report["alpha"]["foreground_touches_edge"])
        self.assertEqual(report["comparisons"]["reference"]["foreground_iou"], 1.0)
        with Image.open(proof) as pair:
            self.assertEqual(pair.size, (48, 24))
            self.assertEqual(pair.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(pair.getpixel((24, 0)), (0, 0, 0))
        with self.assertRaisesRegex(SystemExit, "new .png"):
            self.run_cli("inspect", "--image", str(source), "--preview", str(target))
        self.api.assert_not_called()

    def test_palette_transparency_and_size_change(self):
        indexed = Image.new("P", (8, 8))
        indexed.putpixel((0, 0), 1)
        indexed.info["transparency"] = 0
        source, target = self.root / "indexed.png", self.root / "ref.png"
        source.write_bytes(encoded(indexed))
        target.write_bytes(encoded(cutout()))
        report = mod.inspect_image(source, transparent=True, compare={"original": target})
        self.assertEqual(report["errors"], [])
        self.assertTrue(report["alpha"]["foreground_touches_edge"])
        self.assertEqual(report["comparisons"]["original"]["reason"], "different dimensions")

    def test_opaque_comparison_reports_visual_change_without_fake_iou(self):
        a, b = self.root / "a.png", self.root / "b.png"
        a.write_bytes(encoded(Image.new("RGB", (16, 16), "black")))
        b.write_bytes(encoded(Image.new("RGB", (16, 16), "white")))
        result = mod.inspect_image(a, compare={"parent": b})["comparisons"]["parent"]
        self.assertEqual(result["mean_rgb_change"], 1)
        self.assertNotIn("foreground_iou", result)

    def test_batch_all_outputs_reviewed_and_bad_alpha_fails(self):
        self.api.return_value = reply(encoded(cutout()), encoded(Image.new("RGB", (8, 8))))
        self.write_jobs([{"name": "cut", "prompt": "blue", "n": 2, "background": "transparent"}])
        with self.assertRaises(SystemExit):
            self.run_cli("batch", "--input", str(self.input), "--out-dir", str(self.out))
        result = json.loads((self.out / "batch-summary.json").read_text())[0]
        self.assertEqual(len(result["reviews"]), 2)
        self.assertEqual(result["cost"], 0.01)
        self.assertEqual(result["reviews"][0]["errors"], [])
        self.assertIn("missing alpha", result["status"])
        self.assertTrue((self.out / "cut-1.alpha-preview.png").is_file())

    def test_preview_write_failure_stops_paid_batch_and_keeps_receipt(self):
        self.api.return_value = reply(encoded(cutout()))
        self.write_jobs([{"name": "cup", "prompt": "cup", "background": "transparent"},
                         {"name": "next", "prompt": "next"}])
        with patch("image_review._preview", side_effect=OSError("disk full")):
            with self.assertRaises(SystemExit):
                self.run_cli("batch", "--input", str(self.input), "--out-dir", str(self.out))
        self.api.assert_called_once()
        summary = json.loads((self.out / "batch-summary.json").read_text())
        self.assertEqual(summary[0]["error_type"], "output")
        self.assertEqual(summary[0]["cost"], 0.01)
        self.assertIn("disk full", (self.out / "cup.json").read_text())

    def test_batch_preflight_preview_collision_and_missing_dependency(self):
        row = {"prompt": "cup", "name": "tea", "background": "transparent", "n": 2}
        with self.assertRaisesRegex(SystemExit, "collision"):
            self.run_batch([row, {"prompt": "spill", "name": "tea-2.alpha-preview"}])
        with patch("image_review.Image", None), self.assertRaisesRegex(SystemExit, "Pillow"):
            self.run_batch([{"prompt": "first"}, row])
        self.api.assert_not_called()
        self.assertFalse(self.out.exists())


class SessionTests(OfflineTests):
    def setUp(self):
        super().setUp()
        self.src = self.root / "input.jpg"
        self.src.write_bytes(encoded(cutout()))
        self.api.return_value = reply(encoded(cutout("red")))
        self.first = ("--model", "flare", "--image", str(self.src), "--background", "transparent",
                      "--quality", "high", "--complexity", "low", "--aspect", "3:4",
                      "--output-format", "png", "--keep", "Keep shape")

    def edit(self, *args):
        return self.run_cli("edit", "--session", str(self.out), "--prompt", "recolor", *args)

    def history(self, *args):
        return json.loads(self.run_cli("session", str(self.out), *args))

    def test_initial_review_uses_captured_source_even_if_user_moves_file(self):
        def generate(*_):
            self.src.unlink()
            return reply(encoded(cutout("red")))

        self.api.side_effect = generate
        self.edit(*self.first)
        self.assertEqual(self.history()["current"], "v001")
        review = json.loads((self.out / "v001/image.json").read_text())["reviews"][0]
        self.assertEqual(review["comparisons"]["original"]["foreground_iou"], 1)

    def test_standalone_edit_requires_a_reference(self):
        with self.assertRaisesRegex(SystemExit, "--image"):
            self.run_cli("edit", "--out", str(self.out / "cup.png"), "--prompt", "recolor")
        self.api.assert_not_called()

    def test_extra_outputs_never_write_unreserved_variant_paths(self):
        self.out.mkdir()
        other = self.out / "tea-1.png"
        other.write_bytes(b"existing variant")
        self.api.return_value = reply(encoded(cutout()), encoded(cutout("red")))
        with self.assertRaisesRegex(SystemExit, "more images"):
            self.run_cli("generate", "--out", str(self.out / "tea.png"), "--prompt", "tea")
        self.assertEqual(other.read_bytes(), b"existing variant")

    def test_malformed_cost_does_not_break_session_checkpoint(self):
        self.api.return_value = reply(encoded(cutout()), cost="unavailable")
        self.edit(*self.first)
        history = self.history()
        self.assertEqual(history["current"], "v001")
        self.assertEqual(history["unknown_cost_count"], 1)
        self.assertIsNone(history["versions"]["v001"]["cost"])

    def test_first_preview_writes_nothing(self):
        preview = json.loads(self.edit(*self.first, "--dry-run"))
        self.assertEqual(preview["session"]["version"], "v001")
        self.assertIn("Keep shape", preview["request"]["prompt"])
        self.assertFalse(self.out.exists())
        self.api.assert_not_called()

    def test_chaining_checkout_branch_and_independent_keep_lists(self):
        self.edit(*self.first)
        self.src.unlink()
        self.api.return_value = reply(encoded(cutout("yellow")), cost=0.02)
        self.edit("--keep", "Yellow", "--quality", "medium")
        second = self.api.call_args.args[0]
        self.assertEqual(second["input_references"][0]["image_url"]["url"],
                         mod.data_url(self.out / "v001/image.png"))
        self.assertEqual(second["provider"]["options"]["openai"]["complexity"], "low")
        self.assertEqual(second["model"], "openai/gpt-image-2.6-flare")
        self.assertEqual(second["aspect_ratio"], "3:4")
        self.assertEqual(second["background"], "transparent")
        self.assertEqual(second["output_format"], "png")
        self.assertEqual(second["quality"], "medium")
        self.assertEqual(self.history("--checkout", "v001")["current"], "v001")
        self.edit("--keep", "Green", "--with-original")
        third = self.api.call_args.args[0]
        self.assertEqual(third["quality"], "high")
        self.assertEqual(len(third["input_references"]), 2)
        self.assertEqual(third["input_references"][1]["image_url"]["url"],
                         mod.data_url(self.out / "v001/ref-1.png"))
        self.assertNotIn("Yellow", third["prompt"])
        self.edit("--from-version", "v002", "--reset-keep", "--keep", "Blue")
        history = self.history()
        self.assertEqual(history["current"], "v004")
        self.assertEqual(history["versions"]["v004"]["parent"], "v002")
        self.assertEqual(history["versions"]["v004"]["keep"], ["Blue"])
        self.assertEqual(history["versions"]["v003"]["parent"], "v001")
        self.assertEqual(history["known_cost"], 0.07)
        self.assertEqual(history["unknown_cost_count"], 0)
        self.assertNotIn("base64", json.dumps(history))
        report = json.loads((self.out / "v004/image.json").read_text())["reviews"][0]
        self.assertEqual(report["comparisons"]["original"]["foreground_iou"], 1.0)
        self.assertEqual(report["comparisons"]["parent"]["foreground_iou"], 1.0)
        self.assertEqual(self.api.call_count, 4)

    def test_original_replay_ignores_intermediate_edits_and_keeps(self):
        self.edit(*self.first)
        self.edit("--keep", "Red knob")
        self.edit("--from-version", "original")
        body = self.api.call_args.args[0]
        self.assertEqual(body["input_references"][0]["image_url"]["url"], mod.data_url(self.src))
        self.assertEqual(body["prompt"], "recolor")
        self.assertEqual(body["background"], "transparent")
        self.assertEqual(body["quality"], "high")
        history = self.history()
        self.assertEqual(history["versions"]["v003"]["parent"], "original")
        self.assertEqual(history["versions"]["v003"]["references"], ["v001/ref-1.png"])
        self.assertEqual(self.history("--checkout", "original")["current"], "original")

    def test_start_from_generation_and_move_session(self):
        self.run_cli("generate", "--session", str(self.out), "--model", "banana", "--prompt", "cup",
                     "--resolution", "2K", "--background", "transparent")
        self.assertEqual(self.history()["original"], "v001/image.png")
        self.out = self.out.rename(self.root / "moved")
        preview = json.loads(self.edit("--dry-run", "--with-original"))
        self.assertEqual(len(preview["request"]["input_references"]), 1)
        self.assertEqual(preview["request"]["resolution"], "2K")
        self.assertFalse((self.out / "v002").exists())
        self.assertEqual(self.api.call_count, 1)

    def test_failure_keeps_head_and_unknown_cost_is_not_zero(self):
        self.edit(*self.first)
        self.api.return_value = reply(encoded(Image.new("RGB", (10, 10))), cost=0.25)
        with self.assertRaisesRegex(SystemExit, "missing alpha"):
            self.edit()
        with self.assertRaisesRegex(SystemExit, "unsuccessful"):
            self.history("--checkout", "v002")
        self.api.side_effect = TimeoutError("timeout")
        with self.assertRaisesRegex(SystemExit, "timeout"):
            self.edit()
        history = self.history()
        self.assertEqual(history["current"], "v001")
        self.assertEqual(history["known_cost"], 0.26)
        self.assertEqual(history["unknown_cost_count"], 1)
        self.assertEqual(len(history["versions"]), 3)
        self.assertTrue((self.out / "v002/image.json").is_file())
        self.assertEqual(json.loads(self.edit("--dry-run"))["session"]["parent"], "v001")

    def test_no_stale_settings_on_size_or_model_change(self):
        self.edit(*self.first)
        for flags in (("--size", "1024x1024"), ("--model", "banana")):
            body = json.loads(self.edit(*flags, "--dry-run"))["request"]
            self.assertEqual(body["background"], "transparent")
            if "--size" in flags:
                self.assertNotIn("aspect_ratio", body)
            else:
                self.assertNotIn("quality", body)
                self.assertNotIn("provider", body)
                self.assertNotIn("output_format", body)
        with self.assertRaisesRegex(SystemExit, "background"):
            self.edit("--model", "muse")
        self.assertEqual(self.api.call_count, 1)

    def test_invalid_or_concurrent_sessions_never_pay(self):
        for flags in ((), ("--from-version", "v008"), ("--n", "2"), ("--output-format", "gif")):
            with self.assertRaises(SystemExit):
                self.edit(*flags)
        self.out.mkdir()
        lock = self.out / ".writing"
        lock.mkdir()
        with self.assertRaisesRegex(SystemExit, "busy"):
            self.edit(*self.first)
        lock.rmdir()
        self.api.assert_not_called()
        self.edit(*self.first)
        shutil.rmtree(self.out / "v001")
        with self.assertRaisesRegex(SystemExit, "missing session output"):
            self.edit()
        self.assertEqual(self.api.call_count, 1)
