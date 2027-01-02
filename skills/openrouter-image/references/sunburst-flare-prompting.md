# Prompting GPT Image 2.6 (`sunburst` / `flare`)

The two GPT Image 2.6 models share one OpenRouter parameter matrix. Use `sunburst` or `flare` and select quality and complexity for the deliverable.

## What these models are good at

- **Exact in-image text**: posters, slides, infographics with many verbatim
  labels; precise hierarchy and counts.
- **Controlled edits**: state the change and preservation list, then inspect
  the regions and attributes that should remain.
- **Transparent backgrounds, natively**: soft alpha, real refraction through
  glass — no downstream cutout needed.
- **Up to 16 reference images** and up to **10 variants per call** (`--n`).

## sunburst vs flare

The two aliases share the same controls. Sunburst emphasizes detail and
consistency across edits; Flare emphasizes speed. Use the requested tier, or start with Sunburst
for a task whose text/layout or edit fidelity needs evaluation. The tier name
is not a guarantee for a particular prompt; inspect the required details.

Model selection and `--quality` are separate controls. Adjust quality when it
addresses a visible requirement, and read actual usage after generation.

## Parameter model

| Lever | Values | Notes |
|---|---|---|
| `--quality` | auto/low/medium/high/xhigh/max | rendering detail, latency, and cost tradeoff |
| `--complexity` | low/medium/high | 2.6 planning before rendering; omitted uses the upstream default |
| `--output-format` | png/jpeg/webp/gif | GIF on 2.6 only, no SVG |
| `--output-compression` | 0–100 | requires explicit jpeg/webp; PNG has no compression knob here |
| `--n` | 1–10 | distinct variants of one prompt |
| `--aspect` | 1:1, 3:2, 2:3, 4:3, 3:4, 16:9, 9:16, 21:9, 4:5, 5:4, 2:1, 1:2, 3:1, 1:3, auto | `auto` allowed |
| `--background` | auto/transparent/opaque | transparency is native |
| references | up to 16 | repeated `--image` |
| streaming | API supported | CLI uses buffered responses |

`complexity` and `quality` are separate: use less planning for a straightforward
draft, more planning for a complex arrangement, and quality for rendering detail.
The CLI sends complexity under `provider.options.openai`, never as a top-level
field. Native OpenAI's default is high; this CLI omits the field when unspecified.
Transparent background requires PNG or WebP and is rejected with JPEG and GIF.

## GIF and markup on OpenRouter

```bash
python3 scripts/openrouter_image.py generate --model flare \
  --prompt "A small lighthouse beacon pulses once and returns to dim. Fixed camera, seamless loop." \
  --output-format gif --frame-count 4 --frame-duration-ms 100 --out output/beacon.gif --dry-run

python3 scripts/openrouter_image.py edit --model sunburst \
  --image desk.png --markup circle.png --prompt "Recolor the circled mug teal. Preserve the rest of the desk. Remove the guide." \
  --out output/desk.png --dry-run
```

The Image API documents top-level `frame_count` (2–64) and
`frame_duration_ms` (20–2000) with GIF output. Providers can impose narrower
limits. Frames share a pixel budget, so start with aspect alone. `n` counts
outputs. Play the result, count frames and check timing and loop continuity.
The CLI saves GIF bytes and flags an unexpected still format. A GIF signature
alone cannot establish motion.

Pass a separate transparent PNG layer at the first reference's encoded
dimensions. The CLI checks headers and alpha capability. Verify that unmarked
areas are transparent and inspect the target after generation. The overlay
uses the same image URL structure as one reference in a separate top-level
`markup` field. It provides guidance without locking pixels.

The [Image API guide](https://openrouter.ai/docs/guides/overview/multimodal/image-generation)
documents both features. [Sunburst](https://openrouter.ai/api/v1/images/models/openai/gpt-image-2.6-sunburst/endpoints)
and [Flare](https://openrouter.ai/api/v1/images/models/openai/gpt-image-2.6-flare/endpoints)
list GIF but omit SVG as of 2027-01-02. The older November 2026 rejection
record applies only to that earlier deployment. GPT 2.5 remains still-only.

In a [2027-01-02 check](../evals/results/2027-01-02-image-api.md), Flare
returned four 100 ms GIF frames and correctly recolored the circled sail on
a three-boat poster. Verify the final-to-first transition even when the
encoded frame timing is correct.

## Prompting patterns

**Text-heavy deliverable — quote every string and keep an allowlist:**

```text
竖版海报，深色背景。仅出现以下文字：
主标题“智能体新纪元”；副标题“2026 全球开发者大会”；
时间“10月18日 上海世博中心”；底部“更强推理 · 更长上下文 · 更低延迟”。
除此以外画面中不出现任何文字。
```

An explicit copy list reduces ambiguity about decorative text; check that the
result contains only those strings, with the correct spelling and counts.

**Structured edit — Change / Preserve:**

```text
Change: only the date, from “2026年3月15日” to “2026年4月8日”,
same font, size, color and position.
Preserve: the title “产品发布会”, the background, the layout, and every
pixel outside the date region.
```

Naming the preserved layout and attributes helps constrain the edit. It does
not establish pixel-identical regions outside the requested change.

**Fuse references — number each image's role:**

```text
Image 1 is the product, image 2 supplies only the style (palette and light).
Keep image 1's product shape and edges identical; do not let image 2 alter it.
```

**Variants:** use `--n 4` for four alternatives to the same prompt in one call.
Use separate prompts when the brief itself changes, and check returned usage
rather than assuming a multi-output call saves money.

## Behavior to expect

- These models support controlled generation and editing. Inspect framing and
  product form after each edit rather than treating preservation as guaranteed.
- Inspect unrequested text or decoration on either model; refine the copy list
  and layout when the brief requires a clean canvas.
- This CLI exposes no mask control. For pixel-exact preservation outside an
  edited region, composite the result deterministically afterward.

## When Banana may fit better

- Reference-based recontextualization where banana's behavior suits the brief;
  reference count alone does not favor banana (GPT accepts 16, banana 14).
- Extreme ratios like 8:1 / 1:8.
- Output canvases beyond the chosen GPT route's supported dimensions. More
  output pixels alone do not imply better visual detail.
