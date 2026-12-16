"""Public data and offline catalog regeneration checks."""

import json
import runpy
from pathlib import Path

mod = runpy.run_path(str(Path(__file__).with_name("refresh-speakers.py")))
ref = mod["REF"]


def test_scene_join_and_markdown_escapes():
    voice = "multi_male_michael-mouse_v3_uranus_bigtts"
    full = f"|Chip 3.0 | `{voice}` |男 |英语 |美式 |"
    escaped = voice.replace("-", r"\-")
    rows = "\n".join(
        f"|{scene} |Chip |{escaped} |英语 |标签 |[clip](https://portal.volccdn.com/a.wav)<br> | |"
        for scene in ["视频配音", "视频配音,通用场景"]
    )
    [entry] = mod["speakers"](full, rows)
    assert entry["scenes"] == ["视频配音", "通用场景"]
    assert entry["trial_url"].endswith("a.wav")


def test_snapshots():
    voices, languages, tags = [
        json.loads((ref / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("speakers", "languages", "tags")
    ]
    assert len({v["voice_id"] for v in voices}) == len(voices) >= 543
    assert len({v["name"].casefold() for v in voices}) == len(voices)
    assert all(v["voice_id"].endswith("_v3_uranus_bigtts") for v in voices)
    assert sum("trial_url" in v for v in voices) >= 69
    assert len(languages) >= 119
    assert sum(v["subtitle"] for v in languages.values()) >= 43
    assert tags["fidelity"]["crying"] == "哭着说"
    assert tags["standard"]["crying"] == "边哭边说"
    assert len(tags["fidelity"]) >= 36 and len(tags["standard"]) >= 82
    assert (ref / "volcengine-speakers.md").read_text(encoding="utf-8") == mod[
        "shortlist"
    ](voices)


def test_tags_are_keyed_by_mode():
    markdown = """## **1.1 fidelity_boost=true**
|[crying] |[哭着说] |
## **1.2 fidelity_boost=false**
|[crying] |[边哭边说] |
# **二、other**
|[crying] |[非 HTTP] |
"""
    assert mod["tags"](markdown) == {
        "fidelity": {"crying": "哭着说"},
        "standard": {"crying": "边哭边说"},
    }
