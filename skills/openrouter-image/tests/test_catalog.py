"""Offline checks for discovery, model version pins and shared request validation."""
import base64
import io
import json
import struct
from unittest.mock import patch

from test_openrouter_image import OfflineTests, PNG_BYTES, mod


class CatalogTests(OfflineTests):
    def test_offline_listing_and_full_ids(self):
        aliases = json.loads(self.run_cli("models"))
        self.assertEqual(set(aliases), {
            "sunburst", "flare", "banana", "muse", "grok", "mai",
            "sunburst-2.5", "flare-2.5", "banana-2.1",
        })
        self.assertEqual(len(aliases), len(set(aliases.values())))
        for name, model_id in aliases.items():
            with self.subTest(name=name):
                self.assertEqual(mod.resolve_model(model_id), name)
                self.assertEqual(mod.model_info(model_id, False)["id"], model_id)
                self.assertEqual(self.request(model_name=name, aspect=None)["model"], model_id)
        self.api.assert_not_called()

    def test_public_discovery_compares_without_enabling_unknown_ids(self):
        remote = {"data": [{"id": "new/image", "supported_parameters": {}},
                           {"id": mod.MODELS["banana"]["id"], "supported_parameters": {"new": {}}}]}
        with patch.object(mod.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(remote).encode())) as get:
            diff = json.loads(self.run_cli("models", "--live"))
        get.assert_called_once_with(mod.API_URL + "/models", timeout=30)
        self.assertEqual(diff["untracked"], ["new/image"])
        self.assertIn(mod.MODELS["banana"]["id"], diff["changed"])
        self.assertIn(mod.MODELS["flare"]["id"], diff["missing"])
        with self.assertRaises(SystemExit):
            mod.resolve_model("new/image")

    def test_unlisted_version_has_live_lookup_and_no_silent_downgrade(self):
        with patch.object(mod.urllib.request, "urlopen", side_effect=OSError("404")) as get:
            with self.assertRaisesRegex(SystemExit, "404"):
                self.run_cli("models", "--live", "--model", "example/future-image")
        get.assert_called_once_with(mod.API_URL + "/models/example/future-image/endpoints", timeout=30)
        for name in ("example/future-image", "unknown"):
            with self.assertRaisesRegex(SystemExit, "unknown model"):
                self.run_batch([{"prompt": "cup"}, {"prompt": "cup", "model": name}])
        self.api.assert_not_called()

    def test_banana_upgrade_and_legacy_pin(self):
        for alias in ("banana", "nano-banana-3", "banana-3"):
            body = self.request(model_name=mod.resolve_model(alias), resolution="8K", background="transparent")
            self.assertEqual(body["model"], "google/gemini-nano-banana-3")
            self.assertEqual(body["background"], "transparent")
            self.assertEqual(body["resolution"], "8K")
        old = "google/gemini-nano-banana-2.1"
        self.assertEqual(mod.resolve_model(old), "banana-2.1")
        self.assertEqual(self.request(model_name="banana-2.1")["model"], old)
        for fields in ({"resolution": "8K"}, {"background": "transparent"}):
            with self.assertRaises(SystemExit):
                self.request(model_name="banana-2.1", **fields)

    def test_muse_edit_batch_and_reference_ceiling(self):
        ref = self.root / "tea.png"
        ref.write_bytes(PNG_BYTES)
        row = {"model": "meta/muse-image-2", "images": [str(ref)] * 10,
               "prompt": "Change the lighting", "resolution": "2.5K", "output_format": "jpeg"}
        self.write_jobs([row])
        request = mod.preflight_batch(self.input, self.out)[0]["request"]
        self.assertEqual(len(request["input_references"]), 10)
        self.assertEqual(request["model"], "meta/muse-image-2")
        self.assertEqual(request["resolution"], "2.5K")
        self.assertNotIn("quality", request)
        with self.assertRaisesRegex(SystemExit, "at most 10 reference"):
            self.run_batch([row, dict(row, images=[str(ref)] * 11)])
        self.api.assert_not_called()

    def test_muse_contact_sheet_and_limits(self):
        preview = json.loads(self.run_cli(
            "generate", "--model", "muse", "--resolution", "768", "--n", "4",
            "--aspect", "16:9", "--output-format", "webp", "--prompt", "tea",
            "--out", str(self.out / "tea.webp"), "--dry-run"))
        self.assertEqual(preview["request"], {
            "model": "meta/muse-image-2", "prompt": "tea", "resolution": "768",
            "aspect_ratio": "16:9", "output_format": "webp", "n": 4,
        })
        self.assertEqual(len(preview["outputs"]), 4)
        for fields in ({"resolution": "8K"}, {"quality": "high"},
                       {"background": "transparent"}, {"n": 11}):
            with self.subTest(fields=fields), self.assertRaises(SystemExit):
                self.request(model_name="muse", **fields)
        self.api.assert_not_called()

    def test_new_detail_and_output_controls(self):
        for name, controls in (
            ("grok", dict(quality="auto", aspect="5:2", n=10)),
            ("muse", dict(resolution="512", n=10)),
            ("sunburst-2.5", dict(aspect="3:1")),
        ):
            with self.subTest(name=name):
                body = self.request(model_name=name, **controls)
                for key, value in controls.items():
                    self.assertEqual(body["aspect_ratio" if key == "aspect" else key], value)

    def test_explicit_pixels_exclude_implicit_aspect(self):
        body = json.loads(self.run_cli("generate", "--size", "2048x1152", "--prompt", "tea",
                                      "--out", str(self.out / "cup.png"), "--dry-run"))["request"]
        self.assertEqual(body["size"], "2048x1152")
        self.assertNotIn("aspect_ratio", body)
        self.assertNotIn("aspect_ratio", self.run_batch([{"prompt": "tea", "model": "muse", "size": "1536x1024"}])[0])
        for fields in ({"size": "2K"}, {"size": "64x0"}, {"size": "123x128"}, {"size": "2048x256"},
                       {"size": "2048x1152", "model_name": "grok"},
                       {"size": "1024x1024", "resolution": "1K", "model_name": "muse"}):
            with self.assertRaisesRegex(SystemExit, "size"):
                self.request(aspect=None, **fields)
        with self.assertRaisesRegex(SystemExit, "aspect"):
            self.request(size="2048x1152")

    def test_unavailable_seed_field_rejected_before_batch(self):
        with self.assertRaisesRegex(SystemExit, "unknown.*seed"):
            self.run_batch([{"model": "muse", "prompt": "tea", "seed": 42}])
        self.api.assert_not_called()

    def test_gif_and_markup_batch_and_invalid_combinations(self):
        ref, overlay = self.root / "ref.png", self.root / "overlay.png"
        ref.write_bytes(PNG_BYTES)
        overlay.write_bytes(PNG_BYTES)
        fields = dict(output_format="gif", frame_count=4, frame_duration_ms=100)
        preview = json.loads(self.run_cli("generate", "--model", "flare", "--output-format", "gif",
                                        "--frame-count", "4", "--frame-duration-ms", "100",
                                        "--prompt", "blink", "--out", str(self.out / "a.gif"), "--dry-run"))
        for key, value in fields.items():
            self.assertEqual(preview["request"][key], value)
        rows = [{"prompt": "blink", **fields},
                {"prompt": "change", "images": [str(ref)], "markup": str(overlay)}]
        self.write_jobs(rows)
        jobs = mod.preflight_batch(self.input, self.out)
        self.assertEqual(jobs[0]["request"]["frame_count"], 4)
        self.assertEqual(jobs[1]["request"]["markup"]["image_url"]["url"], mod.data_url(overlay))
        for bad in ({"frame_count": True}, {"frame_count": 1}, {"frame_duration_ms": 19},
                    {"frame_duration_ms": 2001}, {"model_name": "flare-2.5"}, {"background": "transparent"}):
            with self.assertRaises(SystemExit):
                self.request(**(fields | bad))
        for bad in ({"refs": []}, {"refs": [ref], "model_name": "flare-2.5"}, {"refs": [overlay]}):
            with self.assertRaisesRegex(SystemExit, "markup"):
                self.request(markup=str(overlay), **bad)
        overlay.write_bytes(PNG_BYTES[:16] + struct.pack(">II", 2, 2) + PNG_BYTES[24:])
        with self.assertRaisesRegex(SystemExit, "markup dimensions"):
            mod.run_batch(self.input, self.out, 123)
        self.api.assert_not_called()

    def test_gif_bytes_and_unexpected_still_receipt(self):
        body = self.request(output_format="gif", frame_count=4)
        target = self.out / "blink.png"
        result = mod.execute_request(body, target, 12)
        self.assertEqual(result["error_type"], "generation")
        self.assertEqual(result["cost"], 0.01)
        # Four 1x1 frames alternating between two palette entries.
        header = bytes.fromhex("47494638396101000100800000000000ffffff")
        control = bytes.fromhex("21f904000a0000002c0000000001000100000202")
        gif = header + b"".join(control + bytes((index, 1, 0)) for index in (68, 76, 68, 76)) + b";"
        self.api.return_value["data"][0]["b64_json"] = base64.b64encode(gif).decode()
        result = mod.execute_request(body, target, 12)
        self.assertEqual(result["outputs"], [str(target.with_suffix(".gif"))])
        self.assertEqual(target.with_suffix(".gif").read_bytes(), gif)
        self.assertEqual(result["status"], "ok")
        with self.assertRaisesRegex(SystemExit, "output-only"):
            mod.data_url(target.with_suffix(".gif"))
