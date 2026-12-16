#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.27", "mutagen>=1.47", "python-dotenv>=1", "pillow>=11", "pillow-heif>=1"]
# ///
"""Generate, separate or dub with Doubao Seed Audio 1.5 on Ark."""

import argparse
import base64
import json
import os
import random
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values
from mutagen.mp3 import MP3
from mutagen.wave import WAVE
from PIL import Image

ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/contents/generations"
MODEL = "doubao-seed-audio-1-5-261128"
SPEAKERS_JSON = Path(__file__).resolve().parents[1] / "references/speakers.json"
LANGUAGES = "zh en ja ko de fr pt-BR th id vi ms fil it ru nl pl tr sv es-ES es-MX ar pt-PT fi da no cs hu el ro hi".split()
FORMATS = {"wav": "wav", "mp3": "mp3", "pcm": "pcm", "ogg_opus": "ogg"}
SUBS = {"subtitles.srt", "subtitles.jsonl"}
SOURCE_SUBS = {"subtitles_source.srt", "subtitles_source.jsonl"}
# Ark list prices in CNY per output minute, checked 2026-12-16.
PRICES = {"generate": 1, "video": 6, "separate": 0.35, "dub": 4}
MB = 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_key():
    key = os.getenv("ARK_API_KEY")
    for path in (Path(".env"), Path.home() / ".volcengine.env"):
        if not key and path.is_file():
            key = dotenv_values(path).get("ARK_API_KEY")
    require(key and key.strip(), "Set ARK_API_KEY or use --dry-run")
    return key.strip()


def remote(value, *, tos=False):
    require(isinstance(value, str) and value.strip(), "Expected a non-empty media address")
    url = urlsplit(value)
    schemes = ("http", "https", "tos") if tos else ("http", "https")
    require(
        url.scheme in schemes
        and url.hostname
        and url.username is None
        and not any(c.isspace() for c in value)
        and (url.scheme != "tos" or url.path.strip("/")),
        "Use a public HTTP(S) URL" + (" or authorized tos://bucket/key" if tos else ""),
    )
    return value


def media_url(value, role):
    require(isinstance(value, str) and value.strip(), f"Empty {role}")
    if value.startswith(("speaker://", "file://")):
        require(
            role == "reference_audio"
            and re.fullmatch(r"(speaker://[\w.-]+|file://file-v-[\w.-]+)", value),
            "Only voice references accept speaker://ID or file://file-v-...",
        )
        return value
    if "://" in value:
        return remote(value)
    path = Path(value).expanduser()
    image = role == "reference_image"
    separate = role == "separate_audio"
    limit = 10 if image else 90 if separate else 15
    require(
        path.is_file() and 0 < path.stat().st_size <= limit * MB,
        f"{role} needs a nonempty file up to {limit} MB",
    )
    if image:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        with Image.open(path) as im:
            w, h = im.size
            fmt = im.format.lower()
            if fmt == "heif" and path.suffix.lower() == ".heic":
                fmt = "heic"
            require(fmt in "jpeg png webp bmp tiff gif heic heif".split(), "Unsupported image format")
            require(
                300 <= min(w, h) and max(w, h) <= 6000 and 0.4 <= w / h <= 2.5,
                f"Image {w}x{h} outside 300–6000 px or aspect ratio 0.4–2.5",
            )
            mime = f"image/{fmt}"
    else:
        fmt = path.suffix.lower().lstrip(".")
        require(fmt in ("wav", "mp3"), "Input audio must be WAV or MP3")
        clip = (WAVE if fmt == "wav" else MP3)(path)
        seconds = clip.info.length
        maximum = 360 if separate else 30
        require(2 <= seconds <= maximum, f"{role} duration {seconds:.3f}s outside 2–{maximum}s")
        mime = f"audio/{fmt}"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def glossary(terms):
    require(1 <= len(terms) <= 20, "Use up to 20 terms")
    pairs = []
    for item in terms:
        source, sep, target = item.partition("=")
        pair = {"source": source.strip()}
        if sep:
            pair["target"] = target.strip()
        for word in pair.values():
            require(
                word and len(word) <= 50 and len(word.split()) <= 5,
                "Term needs 1–50 characters and at most 5 words",
            )
        pairs.append(pair)
    return pairs


def build_body(
    *,
    prompt=None,
    voice=None,
    image=None,
    video=None,
    separate=None,
    dub=None,
    target_language=None,
    term=None,
    custom_subtitle=None,
    dialogue_enhancement=None,
    include=None,
    format="wav",
    sample_rate=None,
    speech_rate=None,
    loudness_rate=None,
    pitch_rate=None,
    watermark=False,
):
    for key, items in (("voice", voice), ("term", term), ("include", include)):
        require(
            items is None or (isinstance(items, list) and all(isinstance(v, str) and v for v in items)),
            f"{key} must be a list of strings",
        )
    voice = voice or []
    include = list(dict.fromkeys(include or []))
    require(len(voice) <= 6, "Up to 6 voices including speaker and file IDs")
    require(
        sum([bool(voice or video is not None), image is not None, separate is not None, dub is not None])
        <= 1,
        "Choose one of image, voices/video, separate or dub",
    )
    require(format in FORMATS and isinstance(watermark, bool), "Invalid format or watermark")
    content = []
    body = {"model": MODEL, "content": content, "output_format": format, "watermark": watermark}
    task = "generate"
    allowed = set(SUBS)

    def add(kind, role, url):
        key = kind + "_url"
        content.append({"type": key, "role": role, key: {"url": url}})

    if dub is not None:
        task = "dub"
        require(prompt is None, "Dubbing takes only video, no prompt")
        require(target_language in LANGUAGES, "Choose a supported --target-language (e.g. ja, es-MX)")
        add("video", "dubbing_video", remote(dub, tos=True))
        cfg = {"target_language": target_language}
        allowed.update(SOURCE_SUBS | {"video_url"})
        if custom_subtitle is not None:
            require(term is None, "Custom SRT and glossary terms are mutually exclusive")
            cfg["custom_subtitle"] = {"format": "srt", "url": remote(custom_subtitle, tos=True)}
            allowed = {"video_url"}
        if term is not None:
            cfg["glossaries"] = glossary(term)
        if dialogue_enhancement is not None:
            require(
                dialogue_enhancement in ("off", "low", "medium", "high"), "Invalid dialogue enhancement"
            )
            cfg["dialogue_enhancement"] = dialogue_enhancement
        body["dubbing_config"] = cfg
    else:
        require(
            all(v is None for v in (target_language, term, custom_subtitle, dialogue_enhancement)),
            "Translation options require --dub",
        )
        require(isinstance(prompt, str) and prompt.strip(), "A prompt is required")
        require(
            len(prompt) <= 10000,
            f"Prompt has {len(prompt)} characters, split at 10000 to avoid truncation",
        )
        require("@视频" not in prompt, "Video is read automatically, omit @视频")
        for n in re.findall(r"@音频([0-9]+)", prompt):
            require(1 <= int(n) <= len(voice), f"Missing voice reference for @音频{n}")
        content.append({"type": "text", "text": prompt})
        if separate is not None:
            task = "separate"
            allowed.clear()
            add("audio", "separate_audio", media_url(separate, "separate_audio"))
        if video is not None:
            task = "video"
            allowed.add("video_url")
            add("video", "reference_video", remote(video, tos=True))
        if image is not None:
            add("image", "reference_image", media_url(image, "reference_image"))
        for ref in voice:
            add("audio", "reference_audio", media_url(ref, "reference_audio"))

    require(
        set(include) <= allowed, f"Unsupported include for this task: {sorted(set(include) - allowed)}"
    )
    if include:
        body["include"] = include
    config = {}
    if sample_rate is not None:
        rates = (48000,) if format == "ogg_opus" else (8000, 16000, 24000, 32000, 44100, 48000)
        require(type(sample_rate) is int and sample_rate in rates, f"{format} sample rates: {rates}")
        config["sample_rate"] = sample_rate
    for name, value, low, high in (
        ("speech_rate", speech_rate, -50, 100),
        ("loudness_rate", loudness_rate, -50, 100),
        ("pitch_rate", pitch_rate, -12, 12),
    ):
        if value is not None:
            require(task in ("generate", "video"), f"{task} does not support {name}")
            require(
                type(value) is int and low <= value <= high,
                f"{name} must be an integer in [{low}, {high}]",
            )
            config[name] = value
    if config:
        body["audio_config"] = config
    return task, body


RETRY_HTTP = {408, 429, 500, 502, 503, 504}
HARD_LIMITS = {
    "AccountQuotaExceeded",
    "QuotaExceeded",
    "SetLimitExceeded",
    "ModelAccountTpdRateLimitExceeded",
}


class Pacer:
    """Space POST starts, including retries, within a process (120 RPM)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.next_start = 0.0
        self.stopped = threading.Event()

    def pause(self, delay):
        if self.stopped.wait(delay):
            raise InterruptedError("Generation cancelled before submission")

    def wait(self):
        with self.lock:
            self.pause(max(0, self.next_start - time.monotonic()))
            self.next_start = time.monotonic() + 0.51


def backoff(index, response=None, *, busy=False):
    hint = response.headers.get("retry-after", "") if response is not None else ""
    try:
        minimum = float(hint)
    except ValueError:
        try:
            minimum = parsedate_to_datetime(hint).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            minimum = 0
    ceiling = min(60, 4 * 2**index) if busy else min(16, 2 ** (index + 1))
    return max(minimum, random.uniform(ceiling / 2, ceiling))


def generate(client, payload, key, result, pacer):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    throttles = faults = 0
    while True:
        response = None
        busy = False
        pacer.wait()
        result["attempts"] = 1 + throttles + faults
        try:
            response = client.post(ENDPOINT, headers=headers, content=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            reason = type(exc).__name__
        except httpx.TransportError as exc:
            # A successful synchronous job has no status lookup or idempotency key.
            raise ValueError(
                f"{type(exc).__name__}: submission outcome unknown, check Ark before resubmitting"
            ) from None
        else:
            status = result["http_status"] = response.status_code
            result["log_id"] = response.headers.get("x-request-id") or response.headers.get("x-tt-logid")
            try:
                data = response.json()
            except ValueError:
                data = {}
            error = data.get("error") or {}
            if response.is_success and not error:
                require(data, "Invalid Ark response, submission outcome unknown")
                return data
            code = str(error.get("code", ""))
            reason = f"HTTP {status} {code}".strip()
            busy = status == 429
            if status not in RETRY_HTTP or code.split(".")[0] in HARD_LIMITS:
                raise ValueError(f"{reason} {error.get('message', '')}")
        index = throttles if busy else faults
        delay = backoff(index, response, busy=busy)
        if index >= (20 if busy else 3) or not 0 <= delay <= 900:
            raise ValueError(f"{reason} retry limit reached")
        throttles += int(busy)
        faults += int(not busy)
        result.setdefault("retries", []).append({"reason": reason, "wait_s": round(delay, 2)})
        print(f"{reason}, retry in {delay:.1f}s", file=sys.stderr, flush=True)
        pacer.pause(delay)


def download(client, url, path):
    # Keep GET retries separate. No bearer token on CDN requests.
    remote(url)
    tmp = path.with_suffix(path.suffix + ".part")
    for attempt in range(4):
        response = None
        try:
            with client.stream("GET", url, follow_redirects=True, timeout=120) as response:
                response.raise_for_status()
                with tmp.open("wb") as output:
                    for chunk in response.iter_bytes():
                        output.write(chunk)
                if not tmp.stat().st_size:
                    raise httpx.ReadError("Empty download")
            tmp.replace(path)
            return
        except httpx.HTTPStatusError as exc:
            reason = f"Download HTTP {exc.response.status_code}"
            if exc.response.status_code not in RETRY_HTTP:
                raise ValueError(reason) from None
        except httpx.RequestError as exc:
            reason = type(exc).__name__
        finally:
            tmp.unlink(missing_ok=True)
        delay = backoff(attempt, response)
        if attempt == 3 or not 0 <= delay <= 900:
            raise ValueError(f"{reason} retry limit reached")
        time.sleep(delay)


def download_pending(client, folder, result, pending, start):
    # Before downloading, checkpoint the signed URLs inside the private job directory.
    # Only the checkpoint contains URLs. Delete it after the last successful download.
    checkpoint = folder / ".pending.json"
    metadata = folder / "result.meta.json"
    result["metadata"] = str(metadata)
    result["resume_downloads"] = str(folder)
    files = result.setdefault("files", [])
    errors = list(result.get("output_errors", []))
    for name, item in list(pending.items()):
        require(
            re.fullmatch(
                r"audio-\d+\.(wav|mp3|ogg|pcm)|video\.(mov|mp4)|subtitles(_source)?\.(srt|jsonl)", name
            ),
            "Invalid checkpoint filename",
        )
        try:
            download(client, item["url"], folder / name)
            files.append({"path": str(folder / name), **item["info"]})
            del pending[name]
            if pending:
                save_checkpoint(checkpoint, result, pending)
        except (ValueError, OSError, httpx.HTTPError) as exc:
            errors.append(f"{name}: {exc}")
    if not pending:
        result.pop("resume_downloads", None)
    result["error"] = " | ".join(errors) or None
    result["elapsed_s"] = round(result.get("elapsed_s", 0) + time.monotonic() - start, 2)
    metadata.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if pending:
        save_checkpoint(checkpoint, result, pending)
    else:
        checkpoint.unlink(missing_ok=True)


def save_checkpoint(path, result, pending):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as output:
        json.dump({"result": result, "pending": pending}, output, ensure_ascii=False)
    tmp.replace(path)


def save_files(client, content, body, folder, result, start):
    missing = set(body.get("include", []))
    errors = []
    pending = {}

    def save(name, url, **info):
        pending[name] = {"url": url, "info": info}

    fmt = result.get("output_format") or body.get("output_format", "wav")
    require(fmt in FORMATS, "Unexpected audio format")
    audios = content.get("audios") or []
    if not audios:
        errors.append("Ark returned no audio")
    for i, item in enumerate(audios, 1):
        save(
            f"audio-{i:02}.{FORMATS[fmt]}",
            item.get("url"),
            kind="audio",
            type=item.get("type"),
            description=item.get("description"),
        )
    for key in ("subtitles", "subtitles_source"):
        for item in content.get(key) or []:
            ext = item.get("format")
            require(ext in ("srt", "jsonl"), "Unexpected subtitle format")
            name = f"{key}.{ext}"
            missing.discard(name)
            save(name, item.get("url"), kind=key, format=ext)
    if content.get("video_url"):
        missing.discard("video_url")
        source = next(v["video_url"]["url"] for v in body["content"] if v["type"] == "video_url")
        suffix = Path(urlsplit(content["video_url"]).path).suffix.lower()
        if suffix not in (".mov", ".mp4"):
            suffix = ".mov" if urlsplit(source).path.lower().endswith(".mov") else ".mp4"
        save("video" + suffix, content["video_url"], kind="video")
    if missing:
        errors.append(f"Ark omitted requested outputs: {sorted(missing)}")
    if errors:
        result["output_errors"] = errors
    save_checkpoint(folder / ".pending.json", result, pending)
    download_pending(client, folder, result, pending, start)


def preview(body):
    # Never echo inline media or signed query parameters.
    def scrub(value):
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items()}
        if isinstance(value, list):
            return [scrub(v) for v in value]
        if isinstance(value, str):
            if value[:5].lower() == "data:":
                return value[:value.index(",")] + ",..." if "," in value else "data:..."
            if value[:8].lower().startswith(("https://", "http://", "tos://")):
                return re.split(r"[?#]", value, maxsplit=1)[0]
        return value

    return scrub(body)


def execute(client, options, output, key, pacer):
    start = time.monotonic()
    result = {"error": None}
    try:
        task, body = build_body(**options)
        result.update(task=task, yuan_per_minute=PRICES[task])
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        require(len(payload) <= 128 * MB, "Request exceeds 128 MB, use remote URLs")
        if key is None:
            result["request"] = preview(body)
            return result
        folder = output / f"{task}-{uuid.uuid4().hex[:12]}"
        folder.mkdir(parents=True, mode=0o700)
        result["metadata"] = str(folder / "result.meta.json")
        data = generate(client, payload, key, result, pacer)
        result.update(
            {
                k: data[k]
                for k in (
                    "id",
                    "model",
                    "created",
                    "usage",
                    "output_format",
                    "audio_config",
                    "dubbing_config",
                )
                if k in data
            }
        )
        duration = data.get("usage", {}).get("duration_ms")
        if duration is not None:
            result["estimated_cost_yuan"] = round(duration * PRICES[task] / 60000, 6)
        save_files(client, data.get("content") or {}, body, folder, result, start)
        return result
    except Exception as exc:
        result["error"] = re.sub(
            r"(?i)(?:https?://|tos://|data:)[^\s]+", "<media>", f"{type(exc).__name__}: {exc}"
        )
    result["elapsed_s"] = round(time.monotonic() - start, 2)
    if "metadata" in result:
        try:
            Path(result["metadata"]).write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            result["error"] = f"{result['error'] or ''} Failed to save metadata: {exc}"
    return result


def list_speakers(filters, sort):
    speakers = json.loads(SPEAKERS_JSON.read_text(encoding="utf-8"))
    for item in filters:
        name, sep, value = item.partition("=")
        require(
            sep and name in ("lang", "scene", "gender", "type"),
            "Filter by lang, scene, gender or type with key=value",
        )
        if name == "lang":
            speakers = [s for s in speakers if value.casefold() in map(str.casefold, s["languages"])]
        else:
            speakers = [s for s in speakers if s.get(name) == value]
    if sort:
        speakers.sort(key=lambda s: s["heat"], reverse=True)
    return {
        "total": len(speakers),
        "speakers": [
            {
                "voice": "speaker://" + s["voice_type"],
                **{k: s.get(k) for k in ("name", "gender", "scene", "type", "heat", "trial_url")},
            }
            for s in speakers
        ],
    }


class SingleValue(argparse.Action):
    """Reject duplicate inputs instead of silently processing only the last one."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "Specify once. Use --batch for multiple jobs.")
        setattr(namespace, self.dest, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--prompt-file", action=SingleValue, help="UTF-8 text file")
    parser.add_argument(
        "--voice",
        action="append",
        help="Repeat up to 6: WAV/MP3 path, URL, speaker://ID or file://file-v-...",
    )
    parser.add_argument("--image", action=SingleValue, help="Reference image path or URL")
    parser.add_argument("--video", action=SingleValue, help="Reference video URL or TOS URI")
    parser.add_argument(
        "--separate", action=SingleValue, help="Split WAV/MP3 path or URL according to prompt"
    )
    parser.add_argument(
        "--dub", action=SingleValue, help="Translate a video URL or TOS URI without a prompt"
    )
    parser.add_argument("--target-language", action=SingleValue, choices=LANGUAGES)
    parser.add_argument("--term", action="append", help="Repeat SOURCE=TARGET or HOTWORD")
    parser.add_argument(
        "--custom-subtitle", action=SingleValue, help="Target SRT URL or TOS URI instead of translation"
    )
    parser.add_argument("--dialogue-enhancement", choices=["off", "low", "medium", "high"])
    parser.add_argument(
        "--include",
        action="append",
        choices=sorted(SUBS | SOURCE_SUBS | {"video_url"}),
        help="Repeat for additional artifacts",
    )
    parser.add_argument("--format", choices=FORMATS)
    for opt in ("sample-rate", "speech-rate", "loudness-rate", "pitch-rate"):
        parser.add_argument("--" + opt, type=int)
    parser.add_argument("--watermark", action="store_true", default=None)
    parser.add_argument("--list-speakers", action="store_true")
    parser.add_argument("--filter", action="append", default=[])
    parser.add_argument("--sort", choices=["heat"])
    parser.add_argument(
        "--batch", action=SingleValue, help="JSON array or @file.json, one set of options per job"
    )
    parser.add_argument(
        "--resume-downloads",
        action=SingleValue,
        type=Path,
        metavar="JOB_DIR",
        help="Retry only unfinished downloads from a local job",
    )
    parser.add_argument("--concurrency", type=int, choices=range(1, 6), default=3)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and show redacted requests without network access",
    )
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("seedaudio-output"))
    args = vars(parser.parse_args())
    listing, filters, sort = args.pop("list_speakers"), args.pop("filter"), args.pop("sort")
    batch, concurrency = args.pop("batch"), args.pop("concurrency")
    dry, output = args.pop("dry_run"), args.pop("output_dir")
    prompt_file = args.pop("prompt_file")
    resume = args.pop("resume_downloads")
    options = {k: v for k, v in args.items() if v is not None}
    if resume is not None:
        require(
            not (listing or filters or sort or options or dry) and batch is None and prompt_file is None,
            "Use --resume-downloads by itself",
        )
        resume = resume.resolve()
        state = json.loads((resume / ".pending.json").read_text(encoding="utf-8"))
        require(
            isinstance(state, dict)
            and isinstance(state.get("result"), dict)
            and isinstance(state.get("pending"), dict),
            "Invalid checkpoint",
        )
        # Older checkpoints can contain paths relative to a different working directory.
        for item in state["result"].get("files", []):
            path = resume / Path(item["path"]).name
            require(path.is_file() and path.stat().st_size, f"Missing completed download: {path}")
            item["path"] = str(path)
        with httpx.Client() as client:
            download_pending(client, resume, state["result"], state["pending"], time.monotonic())
        return state["result"]
    if listing:
        require(
            not options and batch is None and prompt_file is None,
            "Use --list-speakers alone with --filter/--sort",
        )
        return list_speakers(filters, sort)
    require(not filters and sort is None, "--filter/--sort require --list-speakers")
    if batch is not None:
        require(not options and prompt_file is None, "Put all generation options in each batch item")
        jobs = json.loads(
            Path(batch[1:]).read_text(encoding="utf-8") if batch.startswith("@") else batch
        )
        require(isinstance(jobs, list) and jobs, "Expected a nonempty JSON array")
    else:
        if prompt_file is not None:
            require("prompt" not in options, "Use prompt or --prompt-file")
            options["prompt"] = Path(prompt_file).read_text(encoding="utf-8")
        jobs = [options]
    key = None if dry else load_key()
    output = output.resolve()
    pacer = Pacer()
    with httpx.Client(timeout=httpx.Timeout(1800, connect=30)) as client:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            try:
                results = list(pool.map(lambda job: execute(client, job, output, key, pacer), jobs))
            except KeyboardInterrupt:
                # Stop waiting workers before executor shutdown waits for in-flight jobs.
                pacer.stopped.set()
                raise
    if batch is None:
        return results[0]
    failures = sum(bool(r["error"]) for r in results)
    return {
        "results": results,
        "success_count": len(jobs) - failures,
        "fail_count": failures,
        "estimated_cost_yuan": round(sum(r.get("estimated_cost_yuan", 0) for r in results), 6),
    }


if __name__ == "__main__":
    try:
        report = main()
    except (OSError, ValueError) as exc:
        report = {"error": str(exc)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report.get("error") or report.get("fail_count"))))
