"""Decode stills locally, inspect alpha and compare silhouettes without altering sources."""

from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageStat
except ImportError:
    Image = None


def require_decoder():
    if Image is None:
        raise SystemExit("Image review requires Pillow. Run with uv run scripts/openrouter_image.py "
                         "or install Pillow in the active Python environment.")


def preview_path(path: Path) -> Path:
    return path.with_suffix(".alpha-preview.png")


def _mask(alpha):
    return alpha.point([0] * 128 + [255] * 128)


def _alpha_stats(alpha, present):
    histogram = alpha.histogram()
    low, high = alpha.getextrema()
    pixels = alpha.width * alpha.height
    mask = _mask(alpha)
    bbox = mask.getbbox()
    # Estimate openings on a bounded grid. Flood fill the exterior via a padded border.
    mask.thumbnail((256, 256), Image.Resampling.NEAREST)
    padded = Image.new("L", (mask.width + 2, mask.height + 2))
    padded.paste(mask, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 255)
    return {
        "present": present, "min": low, "max": high,
        "fully_transparent_ratio": histogram[0] / pixels,
        "partial_ratio": 1 - (histogram[0] + histogram[255]) / pixels,
        "foreground_bbox": bbox,
        "foreground_touches_edge": bool(bbox and (
            bbox[0] == 0 or bbox[1] == 0 or bbox[2] == alpha.width or bbox[3] == alpha.height)),
        "enclosed_clear_ratio_estimate": padded.histogram()[0] / (mask.width * mask.height),
    }


def _rgb_sample(image):
    """Bound memory when comparing appearance on a neutral background."""
    rgba = image.convert("RGBA")
    rgba.thumbnail((256, 256))
    sample = Image.new("RGB", rgba.size, (128, 128, 128))
    sample.paste(rgba, mask=rgba.getchannel("A"))
    return sample


def _compare(source, alpha, path):
    with Image.open(path) as other:
        if other.size != alpha.size:
            return {"reason": "different dimensions", "reference_size": other.size}
        diff = ImageChops.difference(_rgb_sample(source), _rgb_sample(other))
        result = {"mean_rgb_change": sum(ImageStat.Stat(diff).mean) / (3 * 255)}
        ref = other.convert("RGBA").getchannel("A")
    if ref.getextrema()[0] == 255 or alpha.getextrema()[0] == 255:
        return {**result, "reason": "opaque image"}
    a, b = _mask(alpha), _mask(ref)
    union = ImageChops.lighter(a, b).histogram()[255]
    if not union:
        return {**result, "reason": "empty foreground at alpha 128"}
    return {**result, "foreground_iou": ImageChops.darker(a, b).histogram()[255] / union,
            "mean_alpha_change": ImageStat.Stat(ImageChops.difference(alpha, ref)).mean[0] / 255}


def _preview(source, dest):
    thumb = source.convert("RGBA")
    thumb.thumbnail((768, 768))
    width, height = thumb.size
    pair = Image.new("RGB", (2 * width, height), "white")
    pair.paste("black", (width, 0, 2 * width, height))
    for x in (0, width):
        pair.paste(thumb, (x, 0), thumb)
    pair.save(dest, format="PNG")


def inspect_image(path: Path, *, transparent=False, compare=None, preview=None) -> dict:
    """Return structured failures so a paid response still has a receipt."""
    require_decoder()
    result = {"path": str(path), "errors": [], "comparisons": {}}
    try:
        with Image.open(path) as source:
            if getattr(source, "is_animated", False):
                raise ValueError("only still images can be inspected")
            result.update(format=source.format, width=source.width, height=source.height, mode=source.mode)
            present = "A" in source.getbands() or "transparency" in source.info
            alpha = source.getchannel("A") if "A" in source.getbands() else source.convert("RGBA").getchannel("A")
            stats = result["alpha"] = _alpha_stats(alpha, present)
            if transparent:
                if not present:
                    result["errors"].append("missing alpha channel")
                elif stats["max"] == 0:
                    result["errors"].append("fully transparent output has no visible subject")
                elif stats["min"] == 255:
                    result["errors"].append("fully opaque alpha channel")
                elif stats["min"] > 0:
                    result["errors"].append("no fully transparent pixels")
            comparisons = {}
            for label, reference in (compare or {}).items():
                if reference not in comparisons:
                    comparisons[reference] = _compare(source, alpha, reference)
                result["comparisons"][label] = comparisons[reference]
            if preview:
                try:
                    _preview(source, preview)
                    result["preview"] = str(preview)
                except OSError as exc:
                    result["error_type"] = "output"
                    result["errors"].append(f"could not save preview {preview}: {exc}")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        result["errors"].append(f"image review failed: {exc}")
    return result
