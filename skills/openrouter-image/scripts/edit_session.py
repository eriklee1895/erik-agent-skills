"""Local, append-only edit lineages. No server-side conversation state."""

import base64
import json
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from image_review import require_decoder


def _inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise SystemExit(f"session path escapes its directory: {relative}")
    return path


def read_state(root):
    file = _inside(root, "session.json")
    if not file.exists():
        return {"schema": 1, "current": None, "original": None, "versions": {},
                "known_cost": 0, "unknown_cost_count": 0}
    try:
        state = json.loads(file.read_text(encoding="utf-8"))
        if state["schema"] != 1 or not isinstance(state["versions"], dict):
            raise ValueError("unsupported session format")
        return state
    except (ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"invalid session.json: {exc}") from None


@contextmanager
def _writer(root, expected):
    """Keep a stale plan from overwriting a newer checkout or paid attempt."""
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".writing"
    try:
        lock.mkdir()
    except FileExistsError:
        raise SystemExit("session busy (.writing). Check the active run before retrying.") from None
    try:
        if expected != read_state(root):
            raise SystemExit("session changed during preflight. Inspect history and retry.")
        yield
    finally:
        lock.rmdir()


def _version(root, state, key):
    if key == "original" and state["original"]:
        first = next(v for v in state["versions"].values() if v["status"] == "ok")
        entry = {"output": state["original"], "status": "ok", "settings": first["settings"], "keep": []}
    else:
        entry = state["versions"].get(key)
    if not entry or entry["status"] != "ok":
        raise SystemExit(f"version {key} is missing or unsuccessful")
    path = _inside(root, entry["output"])
    if not path.is_file():
        raise SystemExit(f"missing session output: {path}")
    return entry, path


def history(directory, checkout, write_json):
    root = Path(directory).resolve()
    state = read_state(root)
    if not state["versions"]:
        raise SystemExit("session has no versions")
    if checkout is not None:
        _version(root, state, checkout)
        with _writer(root, state):
            state["current"] = checkout
            write_json(root / "session.json", state)
    return state


def plan(args, prompt, refs, resolve_model):
    """Resolve the parent, inherited controls and reference order without writing."""
    if not args.session:
        if args.from_version or args.with_original or args.keep or args.reset_keep:
            raise SystemExit("version and preservation options require --session")
        if not args.out:
            raise SystemExit("provide --out or --session")
        return None
    if args.out or args.n != 1 or args.output_format == "gif":
        raise SystemExit("a session manages its own output path and requires one still per version")
    if not isinstance(prompt, str) or not prompt.strip():
        raise SystemExit("prompt must be a non-empty string.")
    require_decoder()
    root = Path(args.session).resolve()
    state = read_state(root)
    if args.from_version is not None and not args.from_version:
        raise SystemExit("--from-version must name an existing version")
    parent = args.from_version or state["current"]
    version = f"v{len(state['versions']) + 1:03d}"
    folder = _inside(root, version)
    if folder.exists() or (root / version).is_symlink():
        raise SystemExit(f"session output already exists: {folder}")
    compare = {}
    keep = []
    if parent:
        if args.command != "edit":
            raise SystemExit("use edit to continue a session or generate in a new directory")
        entry, base = _version(root, state, parent)
        original = _inside(root, state["original"])
        if not original.is_file():
            raise SystemExit(f"missing original session image: {original}")
        compare = {"parent": base, "original": original}
        refs.insert(0, base)
        if args.with_original and original != base:
            refs.insert(1, original)
        if not args.reset_keep:
            keep.extend(entry["keep"])
        previous = entry["settings"]
        if args.model is None:
            args.model = previous["model"]
        same = resolve_model(args.model) == resolve_model(previous["model"])
        if args.size is None and args.aspect is None and args.resolution is None:
            args.size = previous.get("size")
        if args.size is None:
            args.aspect = args.aspect if args.aspect is not None else previous.get("aspect_ratio")
            if same and args.resolution is None:
                args.resolution = previous.get("resolution")
        if args.background is None:
            args.background = previous.get("background")
        if same:
            for key in ("quality", "complexity"):
                if getattr(args, key) is None:
                    setattr(args, key, previous.get(key))
            if args.output_format is None:
                args.output_format = previous.get("output_format")
            if args.output_compression is None and args.output_format == previous.get("output_format"):
                args.output_compression = previous.get("output_compression")
    elif args.with_original or args.reset_keep:
        raise SystemExit("start a session before using --with-original or --reset-keep")
    if any(not item.strip() for item in args.keep):
        raise SystemExit("--keep must be non-empty")
    keep = list(dict.fromkeys([*keep, *args.keep]))
    return {
        "root": root, "state": state, "output": folder / "image.png", "compare": compare,
        "entry": {"version": version, "parent": parent, "command": args.command,
                  "instruction": prompt, "keep": keep},
    }


def _snapshot(folder, label, image):
    header, payload = image["image_url"]["url"].split(",", 1)
    extension = header.split("/")[1].split(";")[0]
    path = folder / f"{label}.{extension}"
    path.write_bytes(base64.b64decode(payload, validate=True))
    return str(path.relative_to(folder.parent))


def _checkpoint(root, state, write_json):
    attempts = state["versions"].values()
    state["known_cost"] = float(sum(Decimal(str(v["cost"])) for v in attempts if v["cost"] is not None))
    state["unknown_cost_count"] = sum(v["cost"] is None for v in attempts)
    write_json(root / "session.json", state)


def submit(job, body, timeout, execute_request, write_json):
    root, state, entry = job["root"], job["state"], job["entry"]
    version = entry["version"]
    folder = job["output"].parent
    with _writer(root, state):
        settings = {k: v for k, v in body.items()
                    if k not in ("input_references", "markup", "provider", "prompt", "n")}
        if "provider" in body:
            settings["complexity"] = body["provider"]["options"]["openai"]["complexity"]
        entry.update(settings=settings, references=[], cost=None, status="pending")
        state["versions"][version] = entry
        _checkpoint(root, state, write_json)
        folder.mkdir()
        inputs = []
        for i, ref in enumerate(body.get("input_references", []), 1):
            if i == 1 and entry["parent"]:
                inputs.append(str(job["compare"]["parent"].relative_to(root)))
            else:
                inputs.append(_snapshot(folder, f"ref-{i}", ref))
        if "markup" in body:
            entry["markup"] = _snapshot(folder, "markup", body["markup"])
        entry["references"] = inputs
        _checkpoint(root, state, write_json)
        compare = job["compare"]
        if not entry["parent"] and entry["command"] == "edit":
            # Compare against the exact bytes submitted, even if the source moves.
            compare = {"original": root / inputs[0]}
        result = execute_request(body, job["output"], timeout, compare=compare)
        entry.update(cost=result["cost"], status=result["status"], elapsed_seconds=result["elapsed_seconds"])
        if result["outputs"]:
            entry["output"] = str(Path(result["outputs"][0]).relative_to(root))
        if result["status"] == "ok":
            if not state["original"]:
                state["original"] = inputs[0] if entry["command"] == "edit" else entry["output"]
            state["current"] = version
        _checkpoint(root, state, write_json)
        return result
