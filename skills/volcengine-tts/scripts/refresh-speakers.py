#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.12"
# dependencies = ["requests>=2.32"]
# ///
"""Refresh public SeedTTS 3.0 data from Volcengine's Markdown exports."""

import argparse
import json
import re
from pathlib import Path

import requests

REF = Path(__file__).resolve().parents[1] / "references"
BASE = "https://docs.volcengine.com/docs/"
VOICES = "seed-tts-3-0-voice-list"
SCENES = "voice-list-3-0-1"
LANGUAGES = "seed-tts-3-0-language-support"
TAGS = "audio-emotion-tag-inline-best-practices"


def fetch(slug):
    response = requests.get(f"{BASE}zh/doubao-voice/{slug}.md", timeout=30)
    response.raise_for_status()
    return response.content.decode("utf-8-sig")


def rows(markdown):
    for line in markdown.splitlines():
        if line.startswith("|") and not line.startswith("|---") and "**" not in line:
            yield [
                s.strip(" `").replace(r"\-", "-")
                for s in line.strip().strip("|").split("|")
            ]


def languages(markdown):
    result = {}
    for name, code, support, *_ in rows(markdown):
        if code in result or support not in {"支持", "不支持"}:
            raise ValueError(f"Check language row {code}")
        result[code] = {"name": name, "subtitle": support == "支持"}
    return result


def speakers(full, featured):
    result = {}
    for name, voice, gender, native, accent in rows(full):
        if voice in result or not re.fullmatch(r"[\w-]+_v3_uranus_bigtts", voice):
            raise ValueError(f"Check voice ID {voice}")
        result[voice] = dict(
            name=name,
            voice_id=voice,
            gender=gender,
            native=native,
            accent=accent,
            scenes=[],
        )
    for scenes, _, voice, _, _, sample, _ in rows(featured):
        entry = result[voice]
        for scene in scenes.split(","):
            if scene not in entry["scenes"]:
                entry["scenes"].append(scene)
        url = re.search(r"\((https://portal\.volccdn\.com/[^)]+)\)", sample)
        if url:
            entry.setdefault("trial_url", url[1])
    return list(result.values())


def tags(markdown):
    # Chinese spellings of the same English tag can differ between modes.
    result = {"standard": {}, "fidelity": {}}
    for section in markdown.split("# **二、")[0].split("## **1.")[1:]:
        if "fidelity_boost=false" in section.splitlines()[0]:
            mode = "standard"
        elif "fidelity_boost=true" in section.splitlines()[0]:
            mode = "fidelity"
        else:
            raise ValueError("Unknown fidelity mode in tag table")
        for line in section.splitlines():
            if line.startswith("|["):
                pairs = re.findall(r"\[([^\]]+)\]", line)
                for en, zh in zip(pairs[::2], pairs[1::2], strict=True):
                    result[mode][en] = zh
    return result


def shortlist(data):
    url = BASE + "doubao-voice/"
    lines = [
        "# Doubao SeedTTS 3.0 · 音色试听",
        "",
        f"[预置音色]({url}{VOICES})共 {len(data)} 个。[官方场景表]({url}{SCENES})只覆盖部分音色，每个场景按预置表顺序展示最多 5 个。",
        "运行 `uv run scripts/volcengine-tts.py --list-speakers --filter native=英语` 可查询发音人原始语种。所有预置音色均可跨语种合成。",
    ]
    for scene in sorted({s for item in data for s in item["scenes"]}):
        picks = [s for s in data if scene in s["scenes"] and "trial_url" in s]
        lines.extend(
            ["", f"## {scene}", "", "| 试听 | 发音人语种 | voice_id |", "|---|---|---|"]
        )
        for s in picks[:5]:
            lines.append(
                f"| [{s['name']}]({s['trial_url']}) | {s['native']} | `{s['voice_id']}` |"
            )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from-json", action="store_true", help="Rebuild the shortlist offline"
    )
    args = parser.parse_args()
    if args.from_json:
        voices = json.loads((REF / "speakers.json").read_text(encoding="utf-8"))
    else:
        voices = speakers(fetch(VOICES), fetch(SCENES))
        langs = languages(fetch(LANGUAGES))
        modes = tags(fetch(TAGS))
        if (
            len(voices) < 543
            or len(langs) < 119
            or sum("trial_url" in s for s in voices) < 69
            or len(modes["standard"]) < 82
            or len(modes["fidelity"]) < 36
        ):
            raise ValueError(
                "Incomplete public tables. Inspect source changes before replacing snapshots."
            )
        for name, data in (("speakers", voices), ("languages", langs), ("tags", modes)):
            (REF / f"{name}.json").write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
    (REF / "volcengine-speakers.md").write_text(shortlist(voices), encoding="utf-8")
    print(f"{len(voices)} public voices")


if __name__ == "__main__":
    main()
