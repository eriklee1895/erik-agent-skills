"""Offline contract and failure tests. Run from this directory with uv run --with ... pytest."""

import importlib.util
import json
import sys
import wave
from pathlib import Path

import httpx
import pytest
from PIL import Image

spec = importlib.util.spec_from_file_location("audio", Path(__file__).with_name("seed-audio-gen.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
VIDEO = "tos://bucket/film.mov"
URL = "https://cdn.example/clip.wav"


def test_minimal():
    task, body = m.build_body(prompt="音" * 10000)
    assert task == "generate"
    assert body == dict(
        model="doubao-seed-audio-1-5-261128",
        content=[{"type": "text", "text": "音" * 10000}],
        output_format="wav",
        watermark=False,
    )


def test_combined_references():
    refs = [URL, "speaker://abc", "file://file-v-123", URL, URL, URL]
    task, body = m.build_body(
        prompt="@音频6",
        voice=refs,
        video=VIDEO,
        include=["video_url", "subtitles.jsonl"],
        speech_rate=0,
        pitch_rate=12,
        loudness_rate=-50,
        watermark=True,
    )
    assert task == "video"
    assert body["content"][1] == dict(type="video_url", role="reference_video", video_url={"url": VIDEO})
    assert [
        item["audio_url"]["url"] for item in body["content"][2:] if item["role"] == "reference_audio"
    ] == refs
    assert body["audio_config"] == dict(speech_rate=0, pitch_rate=12, loudness_rate=-50)
    assert body["watermark"] is True


def test_dub():
    assert len(set(m.LANGUAGES)) == 30
    for language in m.LANGUAGES:
        task, b = m.build_body(
            dub=VIDEO,
            target_language=language,
            term=["甲=Alpha", "Beta"],
            dialogue_enhancement="high",
            include=["subtitles_source.srt", "video_url"],
        )
        assert task == "dub"
        assert b["content"] == [dict(type="video_url", video_url={"url": VIDEO}, role="dubbing_video")]
        assert b["dubbing_config"] == dict(
            target_language=language,
            glossaries=[dict(source="甲", target="Alpha"), dict(source="Beta")],
            dialogue_enhancement="high",
        )
    _, b = m.build_body(
        dub=VIDEO, target_language="pt-BR", custom_subtitle="tos://b/target.srt", include=["video_url"]
    )
    assert b["dubbing_config"]["custom_subtitle"] == dict(format="srt", url="tos://b/target.srt")


@pytest.mark.parametrize(
    "kw",
    [
        {},
        dict(prompt=" "),
        dict(prompt="a" * 10001),
        dict(prompt="x", voice=[URL] * 7),
        dict(prompt="@音频2", voice=[URL]),
        dict(prompt="@视频1", video=VIDEO),
        dict(prompt="x", image=URL, voice=[URL]),
        dict(prompt="x", image=URL, video=VIDEO),
        dict(prompt="x", video="video.mp4"),
        dict(prompt="x", voice=[VIDEO]),
        dict(prompt="x", voice=["file:///tmp/private"]),
        dict(prompt="x", voice=URL),
        dict(prompt="x", format="ogg_opus", sample_rate=44100),
        dict(prompt="x", sample_rate=40000),
        dict(prompt="x", pitch_rate=-13),
        dict(prompt="x", speech_rate=101),
        dict(prompt="x", loudness_rate=-51),
        dict(prompt="x", include=["video_url"]),
        dict(prompt="x", include=["subtitles_source.srt"]),
        dict(prompt="x", target_language="en"),
        dict(prompt="x", separate=URL, include=["subtitles.srt"]),
        dict(prompt="x", separate=URL, speech_rate=0),
        dict(prompt="x", separate="speaker://a"),
        dict(prompt="x", separate=URL, video=VIDEO),
        dict(prompt="x", separate=URL, voice=[URL]),
        dict(dub=VIDEO, target_language="ja", voice=[URL]),
        dict(dub=VIDEO, target_language="ja", prompt="x"),
        dict(dub=VIDEO),
        dict(dub=VIDEO, target_language="es"),
        dict(dub=VIDEO, target_language="en", pitch_rate=0),
        dict(dub=VIDEO, target_language="en", custom_subtitle="local.srt"),
        dict(dub=VIDEO, target_language="en", custom_subtitle=URL, term=["a"]),
        dict(dub=VIDEO, target_language="en", custom_subtitle=URL, include=["subtitles.srt"]),
        dict(dub=VIDEO, target_language="en", term=["x"] * 21),
        dict(dub=VIDEO, target_language="en", term=["x="]),
        dict(dub=VIDEO, target_language="en", term=["a b c d e f"]),
        dict(dub=VIDEO, target_language="en", term=["x" * 51]),
    ],
)
def test_bad_combinations(kw):
    with pytest.raises(ValueError):
        m.build_body(**kw)


def test_files(tmp_path):
    path = tmp_path / "sample.wav"
    for duration in [1, 2, 30, 31, 360, 361]:
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(16000 * duration))
        for role, limit in [("reference_audio", 30), ("separate_audio", 360)]:
            if 2 <= duration <= limit:
                assert m.media_url(str(path), role).startswith("data:audio/wav;base64,")
            else:
                with pytest.raises(ValueError, match="duration"):
                    m.media_url(str(path), role)
    for dims in [(100, 200), (300, 1000), (300, 600)]:
        img = tmp_path / "image.png"
        Image.new("RGB", dims).save(img)
        if dims == (300, 600):
            _, b = m.build_body(prompt="x", image=str(img))
            assert b["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
            assert m.preview(b)["content"][1]["image_url"]["url"].endswith(",...")
        else:
            with pytest.raises(ValueError):
                m.media_url(str(img), "reference_image")


@pytest.fixture
def waits(monkeypatch):
    sleeps = []
    monkeypatch.setattr(m.time, "sleep", sleeps.append)
    monkeypatch.setattr(m.Pacer, "pause", lambda self, delay: sleeps.append(delay))
    return sleeps


def run(tmp_path, handler, **kw):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return m.execute(client, kw, tmp_path, "fake", m.Pacer())


def test_retry_and_stems(tmp_path, waits):
    events = [
        httpx.ConnectTimeout("connect"),
        httpx.Response(
            429,
            headers={"Retry-After": "12"},
            json={"error": {"code": "ModelAccountConcurrentRequestsLimitExceeded"}},
        ),
        httpx.Response(503, text="bad gateway"),
        httpx.Response(
            200,
            json={
                "id": "request",
                "usage": {"duration_ms": 120000, "final_duration_ms": 60000},
                "content": {
                    "audios": [
                        {"url": URL + "?secret=a", "type": "speaker", "description": "A"},
                        {"url": URL + "?secret=b", "type": "speaker", "description": "B"},
                    ]
                },
            },
        ),
        httpx.Response(502),
        httpx.Response(200, content=b"a"),
        httpx.ReadError("connection lost"),
        httpx.Response(200, content=b"b"),
    ]

    def serve(request):
        if request.method == "POST":
            assert str(request.url) == "https://ark.cn-beijing.volces.com/api/v3/contents/generations"
            assert request.headers["Authorization"] == "Bearer fake"
            assert json.loads(request.content)["content"][1]["role"] == "separate_audio"
        else:
            assert "authorization" not in request.headers
        event = events.pop(0)
        if isinstance(event, Exception):
            raise event
        return event

    r = run(tmp_path, serve, prompt="分两人", separate=URL)
    assert r["error"] is None and not events
    assert r["attempts"] == 4 and 12 in waits
    assert r["estimated_cost_yuan"] == 0.7
    assert [Path(f["path"]).read_bytes() for f in r["files"]] == [b"a", b"b"]
    assert "secret" not in Path(r["metadata"]).read_text()


@pytest.mark.parametrize(
    "status,code,count",
    [
        (400, "InvalidParameter", 1),
        (403, "Forbidden", 1),
        (429, "QuotaExceeded", 1),
        (429, "SetLimitExceeded", 1),
        (429, "ModelAccountConcurrentRequestsLimitExceeded", 21),
        (500, "InternalServiceError", 4),
    ],
)
def test_retry_bounds(tmp_path, waits, status, code, count):
    def serve(req):
        return httpx.Response(status, json={"error": {"code": code, "message": "failed"}})

    r = run(tmp_path, serve, prompt="x")
    assert r["attempts"] == count and code in r["error"]
    if count == 21:
        assert sum(waits) > 450


def test_ambiguous_timeout(tmp_path, waits):
    def serve(req):
        raise httpx.ReadTimeout("late")

    r = run(tmp_path, serve, prompt="x")
    assert r["attempts"] == 1 and "unknown" in r["error"]


def test_video_and_subtitles(tmp_path, waits):
    def serve(req):
        if req.method == "POST":
            return httpx.Response(
                200,
                json={
                    "content": {
                        "audios": [{"url": URL}],
                        "video_url": "https://cdn.example/v",
                        "subtitles": [{"url": URL, "format": "srt"}],
                        "subtitles_source": [{"url": URL, "format": "srt"}],
                    }
                },
            )
        return httpx.Response(200, content=b"data")

    r = run(
        tmp_path,
        serve,
        dub=VIDEO,
        target_language="ja",
        include=["video_url", "subtitles.srt", "subtitles_source.srt"],
    )
    assert not r["error"]
    assert {Path(f["path"]).name for f in r["files"]} == {
        "audio-01.wav",
        "subtitles.srt",
        "subtitles_source.srt",
        "video.mov",
    }


def test_partial_download(tmp_path, waits, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = []

    def serve(req):
        calls.append(req.method)
        if req.method == "POST":
            return httpx.Response(
                200, json={"content": {"audios": [{"url": URL}, {"url": URL + "?key=123"}]}}
            )
        return httpx.Response(200, content=b"" if req.url.query else b"ok")

    r = run(Path("seedaudio-output"), serve, prompt="split", separate=URL)
    assert calls == ["POST"] + ["GET"] * 5
    assert "audio-02.wav" in r["error"] and len(r["files"]) == 1
    assert not list(tmp_path.rglob("*.part"))
    checkpoint = Path(r["resume_downloads"]).resolve() / ".pending.json"
    assert checkpoint.stat().st_mode & 0o777 == 0o600
    assert "key=123" not in Path(r["metadata"]).read_text()

    def recover(req):
        assert req.method == "GET" and req.url.query == b"key=123"
        assert "authorization" not in req.headers
        return httpx.Response(200, content=b"second")

    client = httpx.Client(transport=httpx.MockTransport(recover))
    monkeypatch.setattr(m.httpx, "Client", lambda: client)
    monkeypatch.setattr(m, "load_key", lambda: pytest.fail("no generation key required"))
    monkeypatch.setattr(sys, "argv", ["cli", "--resume-downloads", str(checkpoint.parent)])
    monkeypatch.chdir(tmp_path.parent)
    done = m.main()
    assert not checkpoint.exists() and not done["error"]
    assert [Path(item["path"]).read_bytes() for item in done["files"]] == [b"ok", b"second"]
    assert json.loads(Path(done["metadata"]).read_text()) == done


@pytest.mark.parametrize("code", ["pt-BR", "es-MX"])
def test_language_filter_accepts_region_case(code):
    matches = m.list_speakers(["lang=" + code], None)
    assert matches["total"] and matches == m.list_speakers(["lang=" + code.lower()], None)


def test_cancel_during_backoff_prevents_resubmission(tmp_path):
    pacer = m.Pacer()
    calls = []

    def serve(req):
        calls.append(req.method)
        pacer.stopped.set()
        return httpx.Response(429, json={"error": {"code": "ServerOverloaded"}})

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        result = m.execute(client, {"prompt": "test"}, tmp_path, "fake", pacer)
    assert calls == ["POST"] and "cancelled" in result["error"]
    with pytest.raises(InterruptedError):
        pacer.wait()


def test_dry_batch(tmp_path, monkeypatch):
    path = tmp_path / "jobs.json"
    path.write_text(
        json.dumps([{"prompt": "x", "model": "other"}, {"prompt": "y", "voice": [URL + "?signed=1"]}])
    )
    monkeypatch.setattr(sys, "argv", ["cli", "--batch", "@" + str(path), "--dry-run"])
    monkeypatch.setattr(m, "load_key", lambda: pytest.fail("asked for credentials"))
    summary = m.main()
    assert summary["fail_count"] == summary["success_count"] == 1
    assert "signed" not in str(summary)
    assert summary["results"][1]["request"]["content"][0]["text"] == "y"


@pytest.mark.parametrize(
    "flag",
    [
        "--image",
        "--video",
        "--separate",
        "--dub",
        "--custom-subtitle",
        "--target-language",
        "--batch",
        "--prompt-file",
    ],
)
def test_single_input_cannot_be_overwritten(flag, monkeypatch, capsys):
    value = "ja" if flag == "--target-language" else URL
    monkeypatch.setattr(sys, "argv", ["cli", "--dry-run", flag, value, flag, value])
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    assert "Specify once" in capsys.readouterr().err


@pytest.mark.parametrize(
    "url",
    [
        "HTTPS://example.org/file?sig=do_not_echo_marker",
        "tos://bucket/file?sig=do_not_echo_marker",
        "https://example.org/file#do_not_echo_marker",
    ],
)
def test_redact_signed_media(url, tmp_path):
    options = dict(prompt="voice", video=url)
    _, body = m.build_body(**options)
    assert "do_not_echo_marker" not in str(m.preview(body))
    assert body["content"][1]["video_url"]["url"] == url

    def serve(req):
        return httpx.Response(
            400, json={"error": {"code": "InvalidParameter", "message": f"invalid {url}"}}
        )

    result = run(tmp_path, serve, **options)
    assert "InvalidParameter" in result["error"]
    assert "do_not_echo_marker" not in str(result)
    assert "do_not_echo_marker" not in Path(result["metadata"]).read_text()
