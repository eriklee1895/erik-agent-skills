"""Offline tests for BigMusic duration, section validation and delivery."""

import json
import sys

import pytest

import generate_bgm as bgm


def test_existing_request_and_default():
    assert bgm.build_request_body("钢琴") == {
        "Text": "钢琴",
        "Version": "v5.0",
        "Duration": 60,
        "EnableInputRewrite": False,
    }
    assert bgm.build_request_body("钢琴", 90, rewrite=True)["Duration"] == 90


@pytest.mark.parametrize(
    "spec,seconds",
    [
        ("intro:30", 30),
        ("inst:120", 120),
        ("intro:5,verse:20,outro:5", 30),
        ("intro:5,inst:115", 120),
        ("verse:20,chorus:15,outro:10", 45),
    ],
)
def test_boundaries_and_derived_total(spec, seconds):
    body = bgm.build_request_body("钢琴", segments=spec)
    assert body["Duration"] == seconds == sum(s["Duration"] for s in body["Segments"])
    assert body == bgm.build_request_body("钢琴", seconds, segments=spec)


def test_order_and_repeated_names():
    names = ["intro", "verse", "chorus", "inst", "bridge", "verse", "outro"]
    body = bgm.build_request_body(
        "钢琴", segments=", ".join(n + ":10" for n in names), rewrite=True
    )
    assert body["Segments"] == [{"Name": n, "Duration": 10} for n in names]
    assert body["EnableInputRewrite"] is True


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "outro",
        "intro:10,",
        "chorus:2.5,verse:40",
        "verse:20,bridge:-5",
        "solo:60",
        "intro:29",
        "verse:121",
        "intro:4,inst:60",
        "verse:20,inst:9",
        "inst:100,outro:21",
        "intro:30,,verse:20",
        "intro:10:10,verse:30",
    ],
)
def test_reject_invalid_segments(spec):
    with pytest.raises(ValueError):
        bgm.build_request_body("原声", segments=spec)


@pytest.mark.parametrize(
    "args",
    [
        ["-d", "29"],
        ["--duration", "121"],
        ["-d", "60", "--segments", "inst:45"],
        ["--segments", "intro:30", "--segments", "outro:30"],
    ],
)
def test_bad_cli_exits_before_auth(args, monkeypatch, capsys):
    monkeypatch.setattr(bgm, "load_credentials", lambda: pytest.fail("unexpected credentials"))
    monkeypatch.setattr(sys, "argv", ["bgm", "纯音乐", *args])
    with pytest.raises(SystemExit) as exc:
        bgm.main()
    assert exc.value.code != 0
    assert json.loads(capsys.readouterr().out)["error"]


def test_offline_preview(monkeypatch, capsys):
    monkeypatch.setattr(bgm, "load_credentials", lambda: pytest.fail("dry run used credentials"))
    monkeypatch.setattr(
        sys, "argv", ["bgm", "木琴", "--segments", "intro:10,inst:30,outro:5", "--dry-run"]
    )
    bgm.main()
    result = json.loads(capsys.readouterr().out)
    assert result["duration"] == result["request_body"]["Duration"] == 45
    assert result["request_body"]["Segments"][1] == {"Name": "inst", "Duration": 30}


def test_generation_submits_one_ordered_song(monkeypatch, tmp_path):
    calls = []

    def submit(ak, sk, action, body):
        calls.append((action, body))
        return {"TaskID": "job"}, None, "req"

    monkeypatch.setattr(bgm, "load_credentials", lambda: ("fake", "fake"))
    monkeypatch.setattr(bgm, "submit_action", submit)
    monkeypatch.setattr(
        bgm,
        "poll_task",
        lambda *args: bgm.TaskResult("https://example.org/bgm.wav", None, None, "poll"),
    )
    monkeypatch.setattr(bgm, "download_audio", lambda url, path: path)
    r = bgm.generate(
        "纯音乐",
        None,
        tmp_path / "music.wav",
        segments="intro:10,inst:35,outro:15",
        rewrite=False,
        format="wav",
        timeout_seconds=20,
        dry_run=False,
    )
    assert not r["error"] and r["duration"] == 60
    assert calls == [("GenBGMForTime", r["request_body"])]
    assert [item["Name"] for item in calls[0][1]["Segments"]] == ["intro", "inst", "outro"]
