#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.12"
# dependencies = ["requests>=2.32", "mutagen>=1.47", "python-dotenv>=1.0", "pydantic>=2.8"]
# ///
"""Doubao SeedTTS 3.0 HTTP streaming synthesis and offline catalog lookup."""

import argparse
import base64
import json
import os
import re
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import requests
from dotenv import dotenv_values
from mutagen.mp3 import MP3
from mutagen.oggopus import OggOpus
from mutagen import MutagenError
from pydantic import BaseModel, ConfigDict, Field

MODEL = "doubao-seed-tts-3.0"
BASE = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech"
CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"
REF = Path(__file__).resolve().parents[1] / "references"


def read_table(name):
    return json.loads((REF / f"{name}.json").read_text(encoding="utf-8"))


VOICES = read_table("speakers")
LANGUAGES = read_table("languages")
TAGS = read_table("tags")
PRESETS = {
    key.casefold(): v["voice_id"]
    for v in VOICES
    for key in (v["voice_id"], v["name"], v["name"].removesuffix(" 3.0"))
}


def load_api_key():
    name = "VOLC_SPEECH_API_KEY"
    key = os.environ.get(name, "").strip()
    for path in (Path.cwd() / ".env", Path.home() / ".volcengine.env"):
        if not key and path.is_file():
            key = (dotenv_values(path).get(name) or "").strip()
    if not key:
        raise ValueError(f"Set {name} in the environment, .env or ~/.volcengine.env")
    return key


def query_speakers(filters):
    result = VOICES
    for expr in filters:
        field, _, value = expr.partition("=")
        if field == "scene" and value:
            result = [v for v in result if value in v["scenes"]]
        elif field in {"native", "gender", "accent", "name", "voice_id"} and value:
            result = [v for v in result if v[field] == value]
        else:
            raise ValueError(
                "Use scene, native, gender, accent, name or voice_id with =value"
            )
    return {"total": len(result), "speakers": result}


class Options(BaseModel):
    """The CLI and each batch item use exactly the same parameter validation."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    text: str = Field(min_length=1, max_length=10000)
    speaker: str = "Vivi"
    custom_voice: bool = False
    language: str = "auto"
    format: Literal["mp3", "pcm", "ogg_opus"] = "mp3"
    sample_rate: Literal[8000, 16000, 22050, 24000, 32000, 44100, 48000] | None = None
    bit_rate: Literal[64000, 160000] | None = None
    speed: float = Field(1, ge=0.5, le=2)
    volume: float = Field(1, ge=0.5, le=2)
    pitch: int = Field(0, ge=-12, le=12)
    instructions: list[str] = Field(default_factory=list)
    fidelity_boost: bool = True
    dialect_boost: bool = False
    similarity_boost: bool = False
    subtitle: bool | None = None
    tone: list[str] = Field(default_factory=list)
    session_id: str | None = None
    watermark: bool = False
    text_normalization: bool = True
    markdown_filter: bool = False
    inline_tag: bool | None = None
    ssml: bool = False
    silence_duration: int = Field(0, ge=0, le=30000)

    def output_format(self):
        rate = self.sample_rate or (48000 if self.format == "ogg_opus" else 24000)
        if self.format == "ogg_opus" and rate != 48000:
            raise ValueError("ogg_opus requires 48000 Hz")
        if self.format == "pcm" and self.bit_rate is not None:
            raise ValueError("Omit bit_rate for pcm")
        if self.format == "mp3" and rate == 8000 and self.bit_rate == 160000:
            raise ValueError("8000 Hz MP3 requires 64000 bps")
        output = {"format": self.format, "sample_rate": rate}
        if self.format != "pcm":
            output["bit_rate"] = self.bit_rate or 64000
        return output

    def parse_tags(self):
        if self.inline_tag is False:
            return False
        if self.ssml:
            if self.inline_tag or re.search(r"\[[^\[\]\n]{1,100}\]", self.text):
                raise ValueError("SSML and inline tags are mutually exclusive")
            return False
        tags = re.findall(r"\[([^\[\]\n]{1,100})\]", self.text)
        mode = TAGS["fidelity" if self.fidelity_boost else "standard"]
        for tag in tags:
            if tag not in mode and tag not in mode.values():
                raise ValueError(
                    f"[{tag}] unavailable in this mode. Check --list-tags or use --no-inline-tag for literal brackets and Markdown links"
                )
        return True

    def build(self):
        if not self.text.strip():
            raise ValueError("Empty text")
        if self.custom_voice:
            voice = self.speaker.strip()
            if (
                not voice
                or voice in {".", ".."}
                or voice.casefold() in PRESETS
                or voice.endswith(("_bigtts", "_tob"))
            ):
                raise ValueError(
                    "Supply a registered 3.0 voice ID with --speaker and --custom-voice"
                )
        else:
            voice = PRESETS.get(self.speaker.strip().casefold())
            if not voice:
                raise ValueError(
                    "Unknown 3.0 preset. See --list-speakers or specify --custom-voice for registered voices"
                )
        if self.language != "auto" and self.language not in LANGUAGES:
            raise ValueError(
                "Unknown language_code. Check --list-languages (codes are case sensitive)"
            )
        supported = self.language == "auto" or LANGUAGES[self.language]["subtitle"]
        if self.subtitle and not supported:
            raise ValueError(f"{self.language} does not support subtitles")
        if any(not s.strip() for s in self.instructions) or (
            self.dialect_boost and not self.instructions
        ):
            raise ValueError(
                "Provide a nonempty --instruction for dialect boost or expression control"
            )
        settings = dict(
            speed=self.speed,
            volume=self.volume,
            pitch=self.pitch,
            fidelity_boost=self.fidelity_boost,
            dialect_boost=self.dialect_boost,
            instructions=self.instructions,
        )
        if self.similarity_boost:
            if not self.custom_voice:
                raise ValueError("similarity_boost requires a cloned voice")
            settings["similarity_boost"] = True
        body = {
            "model_id": MODEL,
            "ssml" if self.ssml else "text": self.text,
            "language_code": self.language,
            "output_format": self.output_format(),
            "voice_settings": settings,
            "enable_subtitle": supported if self.subtitle is None else self.subtitle,
            "enable_inline_tag": self.parse_tags(),
            "enable_markdown_filter": self.markdown_filter,
            "text_normalization": self.text_normalization,
            "silence_duration": self.silence_duration,
        }
        if self.session_id is not None:
            if not self.session_id.strip():
                raise ValueError("Empty session_id")
            body["session_id"] = self.session_id
        if self.tone:
            for rule in self.tone:
                if rule.count("/") != 1 or not all(s.strip() for s in rule.split("/")):
                    raise ValueError(
                        "Use --tone 'source/replacement' or --tone '北京/(bei3)(jing1)'"
                    )
            body["pronunciation_dictionary"] = {"tone": self.tone}
        if self.watermark:
            body["watermark"] = {"aigc_watermark": True}
        return voice, body


class ServiceError(Exception):
    def __init__(self, status, frame, trace):
        detail = frame.get("error") if isinstance(frame, dict) else None
        detail = detail if isinstance(detail, dict) else {}
        code = detail.get("code", "unknown")
        for key in ("log_id", "request_id"):
            if detail.get(key):
                trace[key] = detail[key]
        trace.update(http_status=status, error_code=code, param=detail.get("param"))
        self.retry = (
            status == 429
            or status >= 500
            or code
            in {"rate_limit_exceeded", "concurrent_limit_exceeded", "internal_error"}
        )
        super().__init__(
            f"HTTP {status} {code}: {detail.get('message', 'TTS request failed')}"
        )


def read_events(response, audio, trace):
    if response.status_code != 200:
        try:
            error = response.json()
        except ValueError:
            error = {}
        raise ServiceError(response.status_code, error, trace)
    words, sentences = [], []
    ready = False
    for line in response.iter_lines():
        if not line.strip():
            continue
        frame = json.loads(line)
        if not isinstance(frame, dict):
            raise ValueError("Invalid JSONL frame")
        event = frame.get("event")
        if event == "error":
            raise ServiceError(200, frame, trace)
        if not ready and event == "ready":
            ready = True
            trace["session_id"] = frame.get("session_id")
        elif not ready:
            raise ValueError("Expected ready event")
        elif event == "audio":
            chunk = base64.b64decode(frame["audio"], validate=True)
            if not chunk:
                raise ValueError("Empty audio chunk")
            audio.write(chunk)
        elif event == "alignment":
            sentences.append(frame["text"])
            words.extend(frame["words"])
        elif event == "final":
            if frame.get("is_final") is not True or frame.get("reason") != CLOSED:
                raise ValueError(f"Unexpected final event: {frame.get('reason')}")
            if not audio.tell():
                raise ValueError("No audio received")
            return dict(
                words=words,
                text_words=len(words),
                sentence_text="".join(sentences),
                usage=frame.get("usage", {}),
            )
        else:
            raise ValueError(f"Unexpected event: {event}")
    raise requests.ConnectionError("Stream ended before final")


def stream(url, body, api_key, path, trace):
    for attempt in range(3):
        trace.clear()
        trace["request_id"] = str(uuid.uuid4())
        headers = {"X-Api-Key": api_key, "X-Request-Id": trace["request_id"]}
        try:
            with requests.post(
                url,
                headers=headers,
                json=body,
                stream=True,
                allow_redirects=False,
                timeout=(10, 120),
            ) as response:
                trace["log_id"] = response.headers.get("X-Tt-Logid", "")
                with path.open("wb") as audio:
                    return read_events(response, audio, trace)
        except (ServiceError, requests.RequestException) as error:
            if attempt == 2 or (isinstance(error, ServiceError) and not error.retry):
                raise
            time.sleep(2**attempt)


def duration_ms(path, fmt, rate):
    if fmt == "pcm":
        return round(path.stat().st_size * 1000 / (2 * rate))
    reader = MP3 if fmt == "mp3" else OggOpus
    return round(reader(path).info.length * 1000)


def synthesize(item, defaults, directory, key):
    trace = {}
    try:
        if not isinstance(item, dict):
            raise ValueError("Each batch entry must be an object")
        overrides = item.copy()
        for alias, field in (("voice_id", "speaker"), ("language_code", "language")):
            if alias in overrides:
                if field in overrides:
                    raise ValueError(f"Choose one of {field} and {alias}")
                overrides[field] = overrides.pop(alias)
        options = Options.model_validate(defaults | overrides)
        voice, body = options.build()
        url = f"{BASE}/{quote(voice, safe='')}/streaming"
        if key is None:
            return {"url": url, "body": body, "error": None}
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"tts_{uuid.uuid4().hex}.{options.format}"
        part = path.with_suffix(".part")
        sidecar = path.with_suffix(".meta.json")
        try:
            result = stream(url, body, key, part, trace)
            output = body["output_format"]
            meta = dict(
                audio_file=str(path),
                text=options.text,
                speaker=voice,
                voice_id=voice,
                model_id=MODEL,
                language_code=options.language,
                subtitle=body["enable_subtitle"],
                duration_ms=duration_ms(part, options.format, output["sample_rate"]),
                **output,
                **result,
                **trace,
                error=None,
            )
            if meta["subtitle"] and not meta["words"]:
                meta["warning"] = (
                    "No alignment returned. Check language and subtitle support."
                )
            sidecar.write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            part.replace(path)
            return meta
        finally:
            part.unlink(missing_ok=True)
            if not path.exists():
                sidecar.unlink(missing_ok=True)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        MutagenError,
        ServiceError,
    ) as error:
        message = str(error)
        if key:
            message = message.replace(key, "[redacted]")
        return dict(
            audio_file=None,
            duration_ms=None,
            error=message,
            text=item.get("text") if isinstance(item, dict) else None,
            **trace,
        )


def cli():
    parser = argparse.ArgumentParser(
        description=__doc__, argument_default=argparse.SUPPRESS
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("text", nargs="?")
    mode.add_argument(
        "-b", "--batch", help="JSON array of objects with text and option overrides"
    )
    mode.add_argument("--list-speakers", action="store_true")
    mode.add_argument("--list-languages", action="store_true")
    mode.add_argument("--list-tags", action="store_true")
    parser.add_argument(
        "--filter",
        action="append",
        help="scene=教学场景, native=英语, accent=美式, gender=女",
    )
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("tts-output"))
    parser.add_argument("-c", "--concurrency", type=int, default=3)
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate and print URL and body offline"
    )
    parser.add_argument(
        "-s",
        "--speaker",
        "--voice-id",
        help="3.0 preset name or voice ID (default Vivi)",
    )
    parser.add_argument(
        "--custom-voice", action="store_true", help="Use a registered 3.0 ID"
    )
    parser.add_argument(
        "--language", "--language-code", help="auto, zh, en, zh-CN-x-sichuan, ..."
    )
    parser.add_argument("--format", choices=["mp3", "pcm", "ogg_opus"])
    parser.add_argument("--sample-rate", type=int)
    parser.add_argument("--bit-rate", type=int)
    parser.add_argument("--speed", type=float, help="Multiplier 0.5 to 2")
    parser.add_argument("--volume", type=float, help="Multiplier 0.5 to 2")
    parser.add_argument("--pitch", type=int, help="Integer from -12 to 12")
    parser.add_argument(
        "--instruction",
        dest="instructions",
        action="append",
        help="Repeatable direction",
    )
    parser.add_argument(
        "--tone", action="append", help="Repeatable pronunciation rule source/target"
    )
    parser.add_argument("--session-id", help="Serial paragraph or dialogue context")
    parser.add_argument(
        "--silence-duration", type=int, help="Trailing silence in ms, 0 to 30000"
    )
    for option in ("fidelity-boost", "inline-tag", "subtitle", "text-normalization"):
        parser.add_argument("--" + option, action=argparse.BooleanOptionalAction)
    for option in ("dialect-boost", "similarity-boost", "watermark", "ssml"):
        parser.add_argument("--" + option, action="store_true")
    parser.add_argument(
        "--markdown-filter",
        "--latex",
        action="store_true",
        help="Markdown and formula processing",
    )
    return vars(parser.parse_args())


def run(args):
    filters = args.pop("filter", [])
    if args.pop("list_speakers", False):
        return query_speakers(filters)
    if filters:
        raise ValueError("--filter requires --list-speakers")
    if args.pop("list_languages", False):
        return LANGUAGES
    if args.pop("list_tags", False):
        return TAGS["fidelity" if args.get("fidelity_boost", True) else "standard"]
    directory = args.pop("output_dir")
    concurrency = args.pop("concurrency")
    if concurrency < 1:
        raise ValueError("Concurrency must be positive")
    dry_run = args.pop("dry_run", False)
    batch = args.pop("batch", None)
    items = json.loads(batch) if batch is not None else [{}]
    if not isinstance(items, list) or not items:
        raise ValueError("Expected a nonempty JSON array")
    key = None if dry_run else load_api_key()
    # Requests sharing server context must arrive in script order.
    if args.get("session_id") or any(
        isinstance(i, dict) and i.get("session_id") for i in items
    ):
        concurrency = 1
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(
            pool.map(lambda item: synthesize(item, args, directory, key), items)
        )
    if batch is None:
        return results[0]
    failed = sum(r["error"] is not None for r in results)
    return dict(
        results=results,
        total_duration_ms=sum(r.get("duration_ms") or 0 for r in results),
        success_count=len(items) - failed,
        fail_count=failed,
    )


if __name__ == "__main__":
    try:
        result = run(cli())
    except (ValueError, OSError) as exc:
        result = {"error": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(1 if result.get("error") or result.get("fail_count") else 0)
