#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.12"
# dependencies = ["Pillow>=11"]
# ///
"""Generate, edit, and batch-create images through the OpenRouter unified image API.

Run "models" to list local aliases or "models --live" to check the public catalog.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import http.client
import json
import math
import os
import re
import stat
import struct
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import edit_session
from image_review import inspect_image, preview_path, require_decoder

API_URL = "https://openrouter.ai/api/v1/images"

# Endpoint parameters checked 2027-01-02. Supplemental controls (pixel_size,
# markup, complexity) come from the Image API guide and provider allowlists.
MODELS = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
ALIASES = {m["id"]: name for name, m in MODELS.items()}
SHORTCUTS = {"nano-banana-3": "banana", "banana-3": "banana"}


class GenerationError(ValueError):
    """An expected configuration or response error, safe to report to the user."""


def resolve_model(value: str) -> str:
    if not isinstance(value, str):
        raise SystemExit("model must be a string (alias or full OpenRouter id).")
    name = ALIASES.get(value, SHORTCUTS.get(value, value))
    if name in MODELS:
        return name
    raise SystemExit(f"unknown model '{value}'. Run 'models' to list supported IDs.")


def model_info(value: str | None, live: bool) -> dict:
    """Read-only discovery. Never add a provider or change a paid request."""
    if not live:
        if value is None:
            return {name: m["id"] for name, m in MODELS.items()}
        return MODELS[resolve_model(value)]

    route = API_URL + "/models"
    if value is not None:
        model_id = value if "/" in value else MODELS[resolve_model(value)]["id"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", model_id) or ".." in model_id:
            raise SystemExit("expected an author/model ID")
        route += f"/{model_id}/endpoints"
    try:
        with urllib.request.urlopen(route, timeout=30) as response:
            data = json.load(response)
        if value is not None:
            return data
        remote = {m["id"]: m["supported_parameters"] for m in data["data"]}
        return {
            "untracked": [mid for mid in remote if mid not in ALIASES],
            "missing": [mid for mid in ALIASES if mid not in remote],
            "changed": {mid: remote[mid] for mid, alias in ALIASES.items()
                        if mid in remote and remote[mid] != MODELS[alias]["parameters"]},
        }
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"OpenRouter lookup failed for {route}: {exc}") from None


def load_env():
    """Pick up OPENROUTER_API_KEY from a .env in cwd or parents."""
    cur = Path.cwd()
    for d in [cur, *cur.parents]:
        p = d / ".env"
        if p.is_file():
            for raw in p.read_text().splitlines():
                line = raw.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break


IMAGE_EXTENSIONS = {
    "image/png": (".png",),
    "image/gif": (".gif",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/webp": (".webp",),
}


def image_mime(raw: bytes) -> str:
    """Identify supported raster bytes without trusting a filename or MIME label."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    raise GenerationError("image bytes must be PNG, JPEG, WebP, or GIF.")


def dimensions(raw: bytes, mime: str) -> tuple[int, int]:
    """Read encoded canvas dimensions for markup alignment, without decoding pixels."""
    if mime == "image/png" and len(raw) >= 26 and raw[12:16] == b"IHDR":
        return struct.unpack_from(">II", raw, 16)
    if mime == "image/webp" and len(raw) >= 30:
        kind = raw[12:16]
        if kind == b"VP8X":
            return int.from_bytes(raw[24:27], "little") + 1, int.from_bytes(raw[27:30], "little") + 1
        if kind == b"VP8L":
            packed = int.from_bytes(raw[21:25], "little")
            return (packed & 16383) + 1, ((packed >> 14) & 16383) + 1
        if kind == b"VP8 ":
            w, h = struct.unpack_from("<HH", raw, 26)
            return w & 16383, h & 16383
    if mime == "image/jpeg":
        pos = 2
        while pos + 9 <= len(raw) and raw[pos] == 0xff:
            marker = raw[pos + 1]
            if marker == 0xff:
                pos += 1
                continue
            if marker in (0xda, 0xd9):
                break
            if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
                h, w = struct.unpack_from(">HH", raw, pos + 5)
                return w, h
            pos += 2 + int.from_bytes(raw[pos + 2:pos + 4], "big")
    raise SystemExit("could not read reference image dimensions")


def reference(path: Path, *, inspect_size=False, overlay=False):
    if not path.is_file():
        raise SystemExit(f"reference not found: {path}")
    raw = path.read_bytes()
    try:
        mime = image_mime(raw)
    except GenerationError as exc:
        raise SystemExit(f"invalid reference {path}: {exc}") from None
    if mime == "image/gif":
        raise SystemExit("GIF is output-only. Use PNG, JPEG or WebP references.")
    if overlay and (mime != "image/png" or len(raw) < 26 or
                    (raw[25] not in (4, 6) and b"tRNS" not in raw.split(b"IDAT", 1)[0])):
        raise SystemExit("markup requires a transparent PNG overlay.")
    size = dimensions(raw, mime) if inspect_size or overlay else None
    url = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
    return {"type": "image_url", "image_url": {"url": url}}, size


def data_url(path: Path) -> str:
    return reference(path)[0]["image_url"]["url"]


def build_request(model_name: str, prompt: str | None, aspect: str | None, quality: str | None,
                  resolution: str | None, background: str | None, n: int,
                  refs: list[Path], compression: int | None,
                  output_format: str | None = None, complexity: str | None = None,
                  *, size=None, frame_count=None, frame_duration_ms=None,
                  markup=None) -> dict:
    """Apply the same defaults and constraints to single requests and JSONL."""
    m = MODELS[model_name]
    params = m["parameters"]
    body = {"model": m["id"], "n": n, **m.get("defaults", {})}
    if not isinstance(prompt, str) or not prompt.strip():
        raise SystemExit("prompt must be a non-empty string.")
    body["prompt"] = prompt
    if type(n) is not int:
        raise SystemExit("n must be an integer.")
    if not params["n"]["min"] <= n <= params["n"]["max"]:
        raise SystemExit(f"{model_name} accepts n from 1 to {params['n']['max']}.")
    max_refs = params["input_references"]["max"]
    if len(refs) > max_refs:
        raise SystemExit(f"{model_name} accepts at most {max_refs} reference image(s).")

    if size is not None:
        if not isinstance(size, str) or not re.fullmatch(r"[1-9][0-9]{0,8}x[1-9][0-9]{0,8}", size):
            raise SystemExit("size must be WIDTHxHEIGHT in pixels. Use resolution for tiers.")
        if "size" not in params and not m.get("pixel_size"):
            raise SystemExit(f"{model_name} does not support pixel size in this CLI.")
        if aspect is not None or resolution is not None:
            raise SystemExit("use size alone, without aspect_ratio or resolution.")
        w, h = map(int, size.split("x"))
        if m["id"].startswith("openai/") and (w % 16 or h % 16 or max(w, h) > 3 * min(w, h)):
            raise SystemExit("GPT size requires multiples of 16 and at most a 3:1 ratio.")
        body["size"] = size
    elif aspect is None and "aspect_ratio" in params:
        aspect = "1:1"

    for key, value in (("aspect_ratio", aspect), ("quality", quality),
                       ("resolution", resolution), ("background", background),
                       ("output_format", output_format)):
        if value is None:
            continue
        if key not in params:
            raise SystemExit(f"{model_name} does not support {key}.")
        values = params[key]["values"]
        if value not in values:
            raise SystemExit(f"{model_name} {key} must be one of {', '.join(values)}.")
        if (key, value) != ("background", "auto"):
            body[key] = value
    if background == "transparent" and output_format in ("jpeg", "gif"):
        raise SystemExit(f"transparent background cannot use {output_format}. Choose PNG or WebP.")
    if compression is not None:
        rule = params.get("output_compression")
        if not rule:
            raise SystemExit(f"{model_name} does not support output_compression.")
        if type(compression) is not int or not rule["min"] <= compression <= rule["max"]:
            raise SystemExit(f"output_compression must be an integer from {rule['min']} to {rule['max']}.")
        if output_format not in ("jpeg", "webp"):
            raise SystemExit("output_compression requires explicit output_format jpeg or webp.")
        body["output_compression"] = compression
    if complexity is not None:
        if complexity not in m.get("complexity", []):
            raise SystemExit(f"unsupported complexity for {model_name}.")
        body["provider"] = {"options": {"openai": {"complexity": complexity}}}
    for key, value, low, high in (("frame_count", frame_count, 2, 64),
                                  ("frame_duration_ms", frame_duration_ms, 20, 2000)):
        if value is not None:
            if output_format != "gif" or type(value) is not int or not low <= value <= high:
                raise SystemExit(f"{key} requires GIF output and an integer from {low} to {high}.")
            body[key] = value
    if markup is not None:
        if not m.get("markup") or not refs or not isinstance(markup, str) or not markup.strip():
            raise SystemExit("markup requires GPT Image 2.6, a reference and a PNG overlay path.")
        if Path(markup).resolve() == refs[0].resolve():
            raise SystemExit("markup must be separate from the first reference.")
    for i, path in enumerate(refs):
        entry, dims = reference(path, inspect_size=i == 0 and markup is not None)
        body.setdefault("input_references", []).append(entry)
        if i == 0 and markup is not None:
            body["markup"], overlay_dims = reference(Path(markup), overlay=True)
            if overlay_dims != dims:
                raise SystemExit("markup dimensions must match the first reference.")
    return body


def call_api(body: dict, timeout: int) -> dict:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise GenerationError(
            "OPENROUTER_API_KEY is not set. Add it to your environment or a .env file: "
            "OPENROUTER_API_KEY=sk-or-...  (create at https://openrouter.ai/keys)")
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/eriklee1895/erik-agent-skills",
        "X-Title": "openrouter-image skill",
    }
    req = urllib.request.Request(
        API_URL, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def output_paths(out: Path, count: int) -> list[Path]:
    return [out] if count == 1 else [
        out.with_name(f"{out.stem}-{i + 1}{out.suffix}") for i in range(count)
    ]


def check_output_targets(targets: list[Path]):
    """Catch existing directories and file parents without creating outputs."""
    for target in targets:
        if target.exists() and not target.is_file():
            raise SystemExit(f"output target is not a file: {target}")
        parent = target.parent
        while not parent.exists():
            parent = parent.parent
        if not parent.is_dir():
            raise SystemExit(f"output parent is not a directory: {parent}")


def reserved_outputs(out: Path, count: int, transparent=False) -> list[Path]:
    meta = out.with_suffix(".json")
    if str(out.resolve()).casefold() == str(meta.resolve()).casefold():
        raise SystemExit("image output would overwrite its .json metadata; use an image filename.")
    # Reserve the unnumbered path too: a provider may return only one variant.
    images = list(dict.fromkeys([out, *output_paths(out, count)]))
    # Reserve every supported encoding: output suffixes are unknown pre-call.
    suffixes = [suffix for values in IMAGE_EXTENSIONS.values() for suffix in values]
    candidates = [path.with_suffix(suffix) for path in images for suffix in suffixes]
    targets = list(dict.fromkeys([*images, *candidates, meta]))
    if transparent:
        targets.extend(preview_path(image) for image in images)
    check_output_targets(targets)
    return targets


def write_json(path: Path, value):
    """Checkpoint JSON atomically while preserving an existing file's mode."""
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as f:
            temporary = Path(f.name)
            f.write(json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8"))
        if mode is not None:
            temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def save_images(resp: dict, out: Path, paths: list[Path] | None = None) -> list[Path]:
    """Save images one at a time; retain completed paths if a later item fails."""
    if not isinstance(resp, dict):
        raise GenerationError("response must be a JSON object.")
    items = resp.get("data")
    if not isinstance(items, list) or not items:
        raise GenerationError("response contained no image data array.")
    out.parent.mkdir(parents=True, exist_ok=True)
    if paths is None:
        paths = []
    for i, (target, item) in enumerate(zip(output_paths(out, len(items)), items)):
        b64 = item.get("b64_json") if isinstance(item, dict) else None
        if not isinstance(b64, str) or not b64:
            raise GenerationError(f"response data[{i}] must contain a non-empty b64_json string.")
        try:
            data = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raise GenerationError(f"response data[{i}] contains invalid base64.") from None
        extensions = IMAGE_EXTENSIONS[image_mime(data)]
        if target.suffix.lower() not in extensions:
            target = target.with_suffix(extensions[0])
        target.write_bytes(data)
        paths.append(target)
    return paths


def write_meta(out: Path, body: dict, resp: dict, elapsed: float, paths: list[Path], reviews=None):
    meta = {
        "provider": "openrouter",
        "request_model": body["model"],
        "request": body,
        "outputs": [str(p) for p in paths],
        "usage": resp.get("usage"),
        "response": {
            "created": resp.get("created"),
            "images": [
                {"media_type": item["media_type"]} if "media_type" in item else {}
                for item in resp.get("data", []) if isinstance(item, dict)
            ],
        },
        "elapsed_seconds": round(elapsed, 1),
    }
    if reviews:
        meta["reviews"] = reviews
    write_json(out.with_suffix(".json"), meta)


def execute_request(body: dict, out: Path, timeout: int, *, compare=None) -> dict:
    """Attempt once; retain known costs and saved paths even when saving fails."""
    result = {"status": "ok", "outputs": [], "cost": None}
    transparent = body.get("background") == "transparent"
    if transparent or compare is not None:
        require_decoder()
    paths = []
    started = time.monotonic()
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        resp = call_api(body, timeout)
        if isinstance(resp, dict) and isinstance(resp.get("usage"), dict):
            cost = resp["usage"].get("cost")
            if type(cost) in (int, float) and math.isfinite(cost):
                result["cost"] = cost
        # A provider must not write numbered variants outside the preflight reservation.
        items = resp.get("data") if isinstance(resp, dict) else None
        if isinstance(items, list) and len(items) > body.get("n", 1):
            raise GenerationError("provider returned more images than requested")
        save_images(resp, out, paths)
        reviews = []
        if transparent or compare is not None:
            reviews = [inspect_image(p, transparent=transparent, compare=compare,
                                     preview=preview_path(p) if transparent else None)
                       for p in paths]
            result["reviews"] = reviews
        write_meta(out, body, resp, time.monotonic() - started, paths, reviews)
        errors = [f"{r['path']}: {error}" for r in reviews for error in r["errors"]]
        if errors:
            if any(r.get("error_type") == "output" for r in reviews):
                raise OSError(" | ".join(errors))
            raise GenerationError("image review failed: " + " | ".join(errors))
        if compare is not None and paths[0].suffix.lower() == ".gif":
            raise GenerationError("a session requires an editable still")

        if body.get("output_format") == "gif" and any(p.suffix.lower() != ".gif" for p in paths):
            raise GenerationError("requested GIF but received non-GIF output. Check saved paths.")
    except urllib.error.HTTPError as exc:
        with exc:
            result.update(status=f"HTTP {exc.code}: {exc.read(200).decode(errors='replace')}",
                          error_type="http")
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
        result.update(status=f"network error: {exc}", error_type="network")
    except (json.JSONDecodeError, UnicodeError) as exc:
        result.update(status=f"invalid JSON response: {exc}", error_type="response")
    except GenerationError as exc:
        result.update(status=str(exc), error_type="generation")
    except OSError as exc:
        result.update(status=f"could not save output: {exc}", error_type="output")
    result["outputs"] = [str(p) for p in paths]
    result["elapsed_seconds"] = round(time.monotonic() - started, 1)
    return result


# ----------------------------- batch -----------------------------

BATCH_FIELDS = {
    "name", "model", "prompt", "aspect_ratio", "aspect", "quality", "resolution",
    "n", "background", "images", "output_compression",
    "output_format", "complexity", "size", "frame_count", "frame_duration_ms", "markup",
}


def prepare_batch_job(job: dict, line_number: int, out_dir: Path) -> dict:
    """Normalize and validate one JSONL job without network or output writes."""
    if not isinstance(job, dict):
        raise SystemExit("each job must be a JSON object.")
    unknown = set(job) - BATCH_FIELDS
    if unknown:
        raise SystemExit(f"unknown job field(s): {', '.join(sorted(unknown))}.")
    for field, value in job.items():
        if value is None:
            raise SystemExit(f"{field} cannot be null; omit it to use the default.")
    if "aspect_ratio" in job and "aspect" in job and job["aspect_ratio"] != job["aspect"]:
        raise SystemExit("conflicting aspect_ratio and legacy aspect values; use aspect_ratio.")

    model_name = resolve_model(job.get("model", "sunburst"))
    # Keep existing unnamed output names based on the physical, zero-based row.
    name = job.get("name", f"job-{line_number - 1:03d}")
    if not isinstance(name, str) or not name.strip():
        raise SystemExit("name must be a non-empty string.")
    if name in (".", "..") or any(char in name for char in ("/", "\\", "\x00")):
        raise SystemExit("name must be a filename stem without path separators.")
    images = job.get("images", [])
    if not isinstance(images, list) or any(
            not isinstance(path, str) or not path.strip() for path in images):
        raise SystemExit("images must be a list of non-empty reference path strings.")
    body = build_request(
        model_name,
        job.get("prompt"),
        job.get("aspect_ratio", job.get("aspect")),
        job.get("quality"),
        job.get("resolution"),
        job.get("background"),
        job.get("n", 1),
        [Path(path) for path in images],
        job.get("output_compression"),
        job.get("output_format"),
        job.get("complexity"),
        size=job.get("size"), markup=job.get("markup"),
        frame_count=job.get("frame_count"), frame_duration_ms=job.get("frame_duration_ms"),
    )
    return {"line": line_number, "name": name, "model_alias": model_name,
            "request": body, "outputs": [str(p) for p in output_paths(
                out_dir / f"{name}.png", body["n"])]}


def preflight_batch(input_path: Path, out_dir: Path) -> list[dict]:
    """Prepare every request before allowing any paid execution."""
    jobs = []
    summary_path = out_dir / "batch-summary.json"
    check_output_targets([summary_path])
    # Case-insensitive reservations keep batches portable across filesystems.
    reserved = {str(summary_path.resolve()).casefold(): "batch summary"}
    for line_number, line in enumerate(input_path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                job = json.loads(line)
                prepared = prepare_batch_job(job, line_number, out_dir)
                out = out_dir / f"{prepared['name']}.png"
                body = prepared["request"]
                for target in reserved_outputs(out, body["n"], body.get("background") == "transparent"):
                    key = str(target.resolve()).casefold()
                    if key in reserved:
                        raise SystemExit(f"output collision at {target} with {reserved[key]}.")
                    reserved[key] = f"line {line_number}"
                jobs.append(prepared)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"batch line {line_number}: invalid JSON: {exc.msg}.") from None
            except (SystemExit, OSError) as exc:
                raise SystemExit(f"batch line {line_number}: {exc}") from None
    return jobs


def run_batch(input_path: Path, out_dir: Path, timeout: int, dry_run: bool = False) -> int:
    jobs = preflight_batch(input_path, out_dir)
    if dry_run:
        print(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1))
        return 0

    if any(job["request"].get("background") == "transparent" for job in jobs):
        require_decoder()
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"batch: {len(jobs)} job(s)")

    summary = []
    summary_path = out_dir / "batch-summary.json"
    write_json(summary_path, summary)
    for job in jobs:
        name, body = job["name"], job["request"]
        result = execute_request(body, out_dir / f"{name}.png", timeout)
        summary.append({"name": name, "line": job["line"], "model": body["model"], **result})
        # Checkpoint before the next paid call, including failed attempts.
        write_json(summary_path, summary)
        if result["status"] == "ok":
            print(f"  [line {job['line']}] ok  {name} -> {', '.join(result['outputs'])} (${result['cost']})")
        else:
            print(f"  [line {job['line']}] FAIL {name}: {result['status']}")
        if result.get("error_type") == "output":
            print("batch stopped after a local save failure; remaining jobs were not attempted.")
            break
    return int(any(entry["status"] != "ok" for entry in summary))


# ----------------------------- main -----------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    models = sub.add_parser("models", help="list aliases or inspect model capabilities")
    models.add_argument("--model", help="alias or full ID, including untracked IDs with --live")
    models.add_argument("--live", action="store_true", help="GET catalog changes or provider endpoints")

    inspect = sub.add_parser("inspect", help="check a local still or compare its alpha with a reference")
    inspect.add_argument("--image", type=Path, required=True)
    inspect.add_argument("--compare-to", type=Path)
    inspect.add_argument("--require-transparent", action="store_true")
    inspect.add_argument("--preview", type=Path, help="write a new black/white proof PNG")

    history = sub.add_parser("session", help="show version history or select an earlier base")
    history.add_argument("directory")
    history.add_argument("--checkout", metavar="VERSION")

    for command, help_text in (("generate", "text-to-image"), ("edit", "reference-guided edit")):
        p = sub.add_parser(command, help=help_text)
        p.add_argument("--model", help="alias or full ID (default sunburst, inherited in sessions)")
        p.add_argument("--prompt")
        p.add_argument("--prompt-file")
        p.add_argument("--aspect", help="aspect_ratio, default 1:1 where supported")
        p.add_argument("--size", help="WIDTHxHEIGHT pixels instead of aspect and resolution")
        p.add_argument("--quality")
        p.add_argument("--resolution", help="case-sensitive tier, e.g. 2K")
        p.add_argument("--background")
        p.add_argument("--n", type=int, default=1)
        p.add_argument("--output-format", help="png|jpeg|webp|gif where supported")
        p.add_argument("--output-compression", type=int)
        p.add_argument("--complexity", help="low|medium|high (GPT 2.6 planning effort)")
        p.add_argument("--frame-count", type=int, help="GIF frames (2–64, subject to model limits)")
        p.add_argument("--frame-duration-ms", type=int, help="GIF frame duration (20–2000 ms)")
        p.add_argument("--markup", help="transparent PNG overlay on first reference (GPT 2.6)")
        p.add_argument("--image", action="append", default=[], help="reference image (repeatable)")
        destination = p.add_mutually_exclusive_group(required=True)
        destination.add_argument("--out", help="standalone output path")
        destination.add_argument("--session", help="directory for versioned stills")
        p.add_argument("--from-version", help="branch from e.g. v002 within a session")
        p.add_argument("--keep", action="append", default=[], help="persistent session instruction (repeatable)")
        p.add_argument("--reset-keep", action="store_true", help="drop inherited preservation instructions")
        p.add_argument("--with-original", action="store_true", help="add original source after session base")
        p.add_argument("--timeout", type=int, default=600)
        p.add_argument("--dry-run", action="store_true")

    b = sub.add_parser("batch", help="run jobs from a JSONL file")
    b.add_argument("--input", required=True)
    b.add_argument("--out-dir", required=True)
    b.add_argument("--timeout", type=int, default=600)
    b.add_argument("--dry-run", action="store_true",
                   help="validate all jobs and print requests without calling the API or writing outputs")

    args = parser.parse_args()
    if args.command == "models":
        print(json.dumps(model_info(args.model, args.live), ensure_ascii=False, indent=2))
        return
    if args.command == "inspect":
        require_decoder()
        if args.preview:
            if args.preview.suffix.lower() != ".png" or args.preview.exists() or args.preview.is_symlink():
                raise SystemExit("--preview requires a new .png path")
            args.preview.parent.mkdir(parents=True, exist_ok=True)
        report = inspect_image(args.image, transparent=args.require_transparent,
                               compare={"reference": args.compare_to} if args.compare_to else None,
                               preview=args.preview)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["errors"]:
            raise SystemExit(1)
        return
    if args.command == "session":
        print(json.dumps(edit_session.history(args.directory, args.checkout, write_json),
                         ensure_ascii=False, indent=2))
        return
    if not args.dry_run:
        load_env()

    if args.command == "batch":
        code = run_batch(Path(args.input), Path(args.out_dir), args.timeout, args.dry_run)
        if code:
            raise SystemExit(code)
        return

    prompt = Path(args.prompt_file).read_text() if args.prompt_file else args.prompt
    refs = [Path(p) for p in args.image]
    job = edit_session.plan(args, prompt, refs, resolve_model)
    model_name = resolve_model(args.model if args.model is not None else "sunburst")
    if job and job["entry"]["keep"]:
        prompt += "\nPreserve:\n- " + "\n- ".join(job["entry"]["keep"])
    body = build_request(
        model_name, prompt, args.aspect, args.quality, args.resolution,
        args.background, args.n, refs, args.output_compression,
        args.output_format, args.complexity, size=args.size, markup=args.markup,
        frame_count=args.frame_count, frame_duration_ms=args.frame_duration_ms)
    if args.command == "edit" and not refs:
        raise SystemExit("edit requires --image or an existing session")
    out = job["output"] if job else Path(args.out)
    reserved_outputs(out, body["n"], body.get("background") == "transparent")

    if args.dry_run:
        print(json.dumps({"model_alias": model_name, "request": body,
                          **({"session": job["entry"]} if job else {}),
                          "outputs": [str(p) for p in output_paths(out, body["n"])]},
                         ensure_ascii=False, indent=1))
        return

    if job:
        result = edit_session.submit(job, body, args.timeout, execute_request, write_json)
        print(f"session {job['entry']['version']} (current: {job['state']['current']}, "
              f"known cost: ${job['state']['known_cost']}, unknown: {job['state']['unknown_cost_count']})")
    else:
        result = execute_request(body, out, args.timeout)
    if result.get("reviews"):
        print(json.dumps(result["reviews"], ensure_ascii=False))
    if result["status"] != "ok":
        raise SystemExit(f"{result['status']} (reported cost: {result['cost']}; saved: {result['outputs']})")
    print(f"saved {len(result['outputs'])} image(s) in {result['elapsed_seconds']:.0f}s (${result['cost']}):")
    for p in result["outputs"]:
        print(f"  {p}")


if __name__ == "__main__":
    try:
        main()
    except OSError as exc:
        raise SystemExit(f"local I/O failure: {exc}") from None
