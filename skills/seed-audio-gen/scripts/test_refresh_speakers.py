# .agents/skills/seed-audio-gen/scripts/test_refresh_speakers.py
"""Tests for refresh-speakers.build_speakers_md curated quick reference."""
import importlib.util
from datetime import date
from pathlib import Path

import pytest

_MODULE_PATH = Path(__file__).parent / "refresh-speakers.py"
spec = importlib.util.spec_from_file_location("refresh_speakers", str(_MODULE_PATH))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _spk(vt, scene, heat=0, name=None):
    return {
        "voice_type": vt, "name": name or vt, "type": "bigtts",
        "gender": "女", "age": "", "scene": scene, "description": "d",
        "languages": [], "trial_url": "https://example.com/t.wav",
        "heat": heat, "status": "online", "emoji": "",
    }


def test_scene_order_creative_first():
    """通用场景排第一，角色扮演随后，客服/教学靠后，其他垫底"""
    speakers = [
        _spk("a", "客服场景"), _spk("b", "通用场景", heat=5),
        _spk("c", "角色扮演"), _spk("d", "教学场景"),
        _spk("e", "其他"), _spk("f", "视频配音"),
    ]
    md = mod.build_speakers_md(speakers)
    headers = [line for line in md.splitlines() if line.startswith("## ")]
    scene_names = [h.split("（")[0].replace("## ", "") for h in headers]
    assert scene_names[0] == "通用场景"
    assert scene_names[1] == "角色扮演"
    assert scene_names.index("其他") == len(scene_names) - 1
    assert scene_names.index("通用场景") < scene_names.index("视频配音") < scene_names.index("教学场景") < scene_names.index("客服场景")


def test_top_n_truncation_per_scene():
    """每个场景最多列 TOP_VOICES_PER_SCENE 行，但标注总数"""
    speakers = [_spk(f"v{i}", "角色扮演", heat=100 - i) for i in range(12)]
    md = mod.build_speakers_md(speakers)
    # 标注本场景共 12 个
    assert "本场景共 12 个" in md
    # 只列 Top 5
    assert f"列 Top {mod.TOP_VOICES_PER_SCENE}" in md
    rows = [line for line in md.splitlines() if line.startswith("| v")]
    assert len(rows) == mod.TOP_VOICES_PER_SCENE
    # 按 heat 降序，最高热的在前
    assert "v0" in rows[0]


def test_curated_header_does_not_claim_full():
    """头部声明精选速查、全量在 json 且勿读，不再自称全量表格"""
    md = mod.build_speakers_md([_spk("a", "通用场景")])
    assert md.startswith("# seed-tts-2.0 音色速查（精选）")
    assert "精选" in md
    assert "speakers.json" in md
    # 不应再出现旧的「共 N 个音色」全量自称句
    assert "音色速查表\n" not in md  # 旧标题已改为「音色速查（精选）」
    assert "（精选）" in md


def test_list_speakers_request_pins_seed_tts_2():
    """ListSpeakers 必须带 resource_ids=['seed-tts-2.0']"""
    kw = mod.list_speakers_request_kwargs(3)
    assert kw["page"] == 3
    assert kw["resource_ids"] == ["seed-tts-2.0"]
    assert mod.LIST_RESOURCE_IDS == ["seed-tts-2.0"]


def test_filter_keeps_uranus_drops_legacy():
    speakers = [
        _spk("zh_female_vv_uranus_bigtts", "通用场景"),
        _spk("ICL_uranus_zh_female_kefuwanjun_tob", "客服场景"),
        _spk("zh_female_qingxin_mars_bigtts", "通用场景"),
        _spk("zh_male_chunhou_moon_bigtts", "有声阅读"),
        _spk("ICL_zh_female_oldstyle_tob", "角色扮演"),
    ]
    kept = mod.filter_seed_tts_2_voices(speakers)
    assert [s["voice_type"] for s in kept] == [
        "zh_female_vv_uranus_bigtts",
        "ICL_uranus_zh_female_kefuwanjun_tob",
    ]


def test_local_catalog_is_seed_tts_2_only():
    import json

    speakers = json.loads(mod.SPEAKERS_JSON.read_text(encoding="utf-8"))
    assert speakers, "speakers.json should not be empty"
    dropped = [s["voice_type"] for s in speakers if not mod.is_seed_tts_2_voice(s["voice_type"])]
    assert dropped == []


def test_curated_md_file_is_seed_tts_2():
    text = mod.SPEAKERS_MD.read_text(encoding="utf-8")
    assert text.startswith("# seed-tts-2.0 音色速查（精选）")
    assert "ResourceID=seed-tts-2.0" in text
    assert "尚未按" not in text


def test_description_newlines_collapsed_in_table():
    speakers = [_spk("v1", "客服场景", name="营销小楠 2.0")]
    speakers[0]["description"] = "偏低沉的暖女中音。\n讲起营销策略。"
    md = mod.build_speakers_md(speakers)
    rows = [line for line in md.splitlines() if "营销小楠" in line]
    assert len(rows) == 1
    assert rows[0].startswith("| ")
    assert "讲起营销策略" in rows[0]


def test_snapshot_source_and_unwritable_guide(tmp_path, monkeypatch):
    data = tmp_path / "speakers.json"
    guide = tmp_path / "speakers.md"
    monkeypatch.setattr(mod, "SPEAKERS_JSON", data)
    monkeypatch.setattr(mod, "SPEAKERS_MD", guide)
    mod.write_catalog([], fetched_on=date(2026, 9, 3))
    assert "截至 2026-09-03" in guide.read_text()
    mod.write_catalog([])
    assert "抓取日期未知" in guide.read_text()
    monkeypatch.setattr(mod, "SPEAKERS_MD", tmp_path)
    with pytest.raises(OSError):
        mod.write_catalog([_spk("new", "通用场景")])
    assert data.read_text() == "[]\n"
