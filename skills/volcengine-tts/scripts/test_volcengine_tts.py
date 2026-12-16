"""Offline tests for synthesis and the JSONL protocol."""

import base64
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

spec = importlib.util.spec_from_file_location(
    "tts", Path(__file__).with_name("volcengine-tts.py")
)
tts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tts)

READY = {"event": "ready", "session_id": "session"}
CHUNK = {"event": "audio", "audio": base64.b64encode(bytes(480)).decode()}
END = {
    "event": "final",
    "is_final": True,
    "reason": tts.CLOSED,
    "usage": {"characters": 4},
}


def response(*frames, status=200):
    r = requests.Response()
    r.status_code = status
    r.headers["X-Tt-Logid"] = "log"
    r._content = b"\n".join(json.dumps(f).encode() for f in frames)
    r._content_consumed = True
    return r


@pytest.fixture
def post(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(requests, "post", fake)
    monkeypatch.setattr(tts.time, "sleep", lambda delay: None)
    return fake


def test_payload_and_cli(monkeypatch, post):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "tts",
            "[happy]你好",
            "--dry-run",
            "--speaker",
            "云舟",
            "--language",
            "zh-CN-x-sichuan",
            "--dialect-boost",
            "--instruction",
            "讲四川话",
            "--tone",
            "北京/(bei3)(jing1)",
            "--speed",
            "1.2",
            "--volume",
            "0.8",
            "--pitch",
            "1",
            "--watermark",
            "--silence-duration",
            "300",
            "--latex",
        ],
    )
    result = tts.run(tts.cli())
    post.assert_not_called()
    assert (
        result["url"]
        == "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/multi_male_m191_v3_uranus_bigtts/streaming"
    )
    body = result["body"]
    assert body["model_id"] == "doubao-seed-tts-3.0"
    assert body["voice_settings"] == dict(
        instructions=["讲四川话"],
        dialect_boost=True,
        fidelity_boost=True,
        speed=1.2,
        volume=0.8,
        pitch=1,
    )
    assert body["pronunciation_dictionary"] == {"tone": ["北京/(bei3)(jing1)"]}
    assert body["enable_subtitle"] and body["enable_markdown_filter"]
    assert body["watermark"] == {"aigc_watermark": True}
    assert body["silence_duration"] == 300
    assert "req_params" not in body


def test_formats_and_languages():
    _, body = tts.Options(
        text="<speak>Hi</speak>", ssml=True, format="ogg_opus", language="af"
    ).build()
    assert "text" not in body and body["ssml"].startswith("<speak>")
    assert not body["enable_inline_tag"] and not body["enable_subtitle"]
    assert body["output_format"]["sample_rate"] == 48000
    assert tts.Options(text="[curious]Hi", fidelity_boost=False).build()[1][
        "enable_inline_tag"
    ]
    assert tts.query_speakers(["scene=教学场景", "native=中文"])["total"] > 0
    assert tts.query_speakers(["native=英语", "accent=英式"])["total"] > 0


@pytest.mark.parametrize(
    "params",
    [
        {"speaker": "zh_female_vv_uranus_bigtts"},
        {"speed": 0},
        {"volume": 50},
        {"pitch": 13},
        {"language": "af", "subtitle": True},
        {"language": "zh-cn"},
        {"dialect_boost": True},
        {"format": "pcm", "bit_rate": 64000},
        {"sample_rate": 8000, "bit_rate": 160000},
        {"format": "ogg_opus", "sample_rate": 24000},
        {"format": "wav"},
        {"tone": ["no slash"]},
        {"ssml": True, "inline_tag": True},
        {"text": "[curious]Hello"},
        {"text": "[link](url)"},
        {"text": "x" * 10001},
        {"model": "legacy"},
        {"similarity_boost": True},
        {"text": "  "},
    ],
)
def test_validation(params):
    with pytest.raises(ValueError):
        tts.Options.model_validate({"text": "你好"} | params).build()


def test_stream_retry_and_metadata(tmp_path, post):
    def align(word, t):
        return {
            "event": "alignment",
            "text": word,
            "words": [{"word": word, "startTime": t, "endTime": t + 0.01}],
        }

    post.side_effect = [
        response(READY, CHUNK, {"event": "error", "error": {"code": "internal_error"}}),
        response(READY, CHUNK, align("你", 0), CHUNK, align("好", 0.01), END),
    ]
    result = tts.synthesize({"text": "你好", "format": "pcm"}, {}, tmp_path, "test-key")
    assert result["error"] is None
    assert result["sentence_text"] == "你好" and len(result["words"]) == 2
    assert result["duration_ms"] == 20 and result["usage"] == {"characters": 4}
    assert result["session_id"] == "session" and result["log_id"] == "log"
    path = Path(result["audio_file"])
    assert path.stat().st_size == 960
    assert json.loads(path.with_suffix(".meta.json").read_text()) == result
    assert "bit_rate" not in result
    assert post.call_count == 2
    assert set(post.call_args.kwargs["headers"]) == {"X-Api-Key", "X-Request-Id"}


@pytest.mark.parametrize(
    "frames",
    [
        [READY, CHUNK],
        [READY, END],
        [CHUNK, END],
        [READY, CHUNK, END | {"reason": "cancelled"}],
        [READY, CHUNK, {"event": "audio", "audio": "!bad"}, END],
    ],
)
def test_no_partial_output(tmp_path, post, frames):
    post.side_effect = lambda *a, **kw: response(*frames)
    result = tts.synthesize({"text": "你好", "format": "pcm"}, {}, tmp_path, "test-key")
    assert result["error"] and result["audio_file"] is None
    assert not list(tmp_path.iterdir())


def test_batch_isolation_and_errors(tmp_path, post, monkeypatch):
    monkeypatch.setenv("VOLC_SPEECH_API_KEY", "test-key")
    post.side_effect = [
        response(
            {
                "event": "error",
                "error": {
                    "code": "forbidden",
                    "message": "test-key",
                    "request_id": "abc",
                },
            },
            status=403,
        ),
        response(READY, CHUNK, END),
    ]
    items = [
        None,
        {"text": "first"},
        {"text": "second", "speaker": "团子", "format": "pcm"},
    ]
    r = tts.run(
        dict(
            output_dir=tmp_path,
            concurrency=3,
            session_id="one",
            batch=json.dumps(items),
        )
    )
    assert (r["success_count"], r["fail_count"], post.call_count) == (1, 2, 2)
    assert r["results"][1]["request_id"] == "abc"
    assert r["results"][1]["error_code"] == "forbidden"
    assert "test-key" not in str(r)
    assert "tuanzi" in r["results"][2]["speaker"]


def test_explicit_batch_aliases_and_custom_id(tmp_path):
    preview = tts.synthesize(
        dict(
            text="hi",
            voice_id="custom/one",
            custom_voice=True,
            language_code="en",
            similarity_boost=True,
        ),
        {"speaker": "团子", "language": "zh"},
        tmp_path,
        None,
    )
    assert preview["url"].endswith("/custom%2Fone/streaming")
    assert preview["body"]["language_code"] == "en"
    assert preview["body"]["voice_settings"]["similarity_boost"]
    assert tts.synthesize(
        dict(text="hi", speaker="Vivi", voice_id="团子"), {}, tmp_path, None
    )["error"]


def test_ssml_rejects_tags_and_literal_links_survive():
    with pytest.raises(ValueError):
        tts.Options(text="<speak>[happy]hi</speak>", ssml=True).build()
    body = tts.Options(
        text="[hi](url)", inline_tag=False, markdown_filter=True
    ).build()[1]
    assert not body["enable_inline_tag"] and body["enable_markdown_filter"]
