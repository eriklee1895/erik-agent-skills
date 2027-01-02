---
name: openrouter-image
description: "Generate or edit images via OpenRouter with GPT Image 2.6 Sunburst and Flare, Nano Banana 3, Meta Muse Image 2, Grok Imagine Image 2.0 or MAI Image 2.6. Use for posters, product shots, illustrations, reference composites, transparent assets, multi-turn edits, version rollback, alpha checks, GPT GIFs and annotated edits, multi-output drafts, JSONL batches and checking OpenRouter image capabilities. Excludes code-native diagrams and deterministic layout."
---

# OpenRouter Image

Use OpenRouter's dedicated `POST /api/v1/images` route for generation and
reference-guided editing. The CLI saves the returned bytes, actual output
paths, request settings and reported cost. It makes one attempt per job.

## Choose a model

Honor an explicit model and version. When the requested controls conflict,
explain the limitation and offer a compatible approach before switching.
For ordinary work without a preference or special constraints, start with
`sunburst`. Choose directly from the brief. A draft pass is optional.

| Alias | OpenRouter ID | Choose for |
|---|---|---|
| `sunburst` | `openai/gpt-image-2.6-sunburst` | Detailed posters, exact copy, complex edits, transparent assets |
| `flare` | `openai/gpt-image-2.6-flare` | Fast iterations, annotated edits, GIF loops |
| `banana` | `google/gemini-nano-banana-3` | Extreme ratios, large canvases, reference composites, alpha |
| `muse` | `meta/muse-image-2` | Several alternatives to a brief, small drafts, series and edits |
| `grok` | `x-ai/grok-imagine-image-2.0` | Subject-led scenes, targeted changes and reframing |
| `mai` | `microsoft/mai-image-2.6` | Compositions combining subject, product, scene and style sources |

Full IDs are accepted. For legacy jobs, pin `banana-2.1`, `sunburst-2.5`
or `flare-2.5`. Banana 2.1 supports up to 4K without background control.
GPT 2.5 accepts stills without complexity or markup. Keep historical runs on
their original IDs. See [model routing](references/model-routing.md) for
conflicting requirements, version pins and comparison methods.

## Start a job

1. Use `generate` for a new image, `edit` with repeated `--image` arguments
   for a change or composite, and `batch` for a list of distinct jobs.
   Use `--session DIR` in place of `--out` for related edits, history and branches.
2. Identify the required aspect, output type, number of alternatives and
   references. Check the table below before writing the prompt.
3. For demanding tasks, consult the relevant model guide. Specify subject,
   composition, lighting, material, exact copy and the details to preserve.
4. Inspect the normalized request with `--dry-run`. It performs local
   validation without network access, charges or output writes. If asked
   only to estimate or validate, stop there.
5. For requested generation, remove `--dry-run` and run once. Review the
   returned files and metadata before reporting success or starting an edit.

Run from the skill directory with Python 3.12+. Transparent requests, sessions
and local inspection require Pillow. Use `uv run scripts/openrouter_image.py`
in place of `python3 scripts/openrouter_image.py` to load the declared dependency.
Other standalone requests still use the standard library. Elsewhere use the
full script path. Input paths resolve from the
working directory. Supply `OPENROUTER_API_KEY` in the environment or a
`.env` file in the working directory or its ancestors. Keep keys private.
Previews and metadata can include embedded source images.

## Parameter reference

The limits are per request. `--n` counts output files. A reference is one
local PNG, JPEG or WebP passed via `--image`. Leave unused controls out.

| Control | Sunburst / Flare | Banana 3 | Muse 2 | Grok 2.0 | MAI 2.6 |
|---|---|---|---|---|---|
| References | 0–16 | 0–14 | 0–10 | 0–5 | 0–5 |
| Outputs | 1–10 | 1 | 1–10 | 1–10 | 1 |
| `--quality` | auto, low, medium, high, xhigh, max | — | — | low, medium, auto | — |
| `--resolution` | — | 1K, 2K, 4K, 8K | 512, 768, 1K, 1.5K, 2K, 2.5K, 3.5K, 4K | 1K, 2K | — |
| `--size` pixels | Yes | — | Yes | — | Yes |
| `--output-format` | png, jpeg, webp, gif | Provider | png, jpeg, webp | Provider | Provider |
| Transparent background | PNG or WebP | Yes | — | — | — |
| `--aspect auto` | Yes | — | — | Yes | Yes |

**Shape and pixels.** Default aspect is 1:1. Use `--aspect 3:4` or another
supported ratio. Add a case-sensitive resolution tier when supported.
Banana defaults to 1K. Muse and Grok omit resolution unless supplied.
Use `--size 2048x1152` alone for a pixel request. The CLI rejects combining
it with aspect or resolution. GPT edges must be multiples of 16 with a
long-to-short ratio up to 3:1. Verify dimensions after decoding. Providers
can approximate, clamp or reject sizes. The CLI does no cropping or resizing.

**Detail and planning.** GPT defaults to `--quality auto`. GPT 2.6 also takes
`--complexity low|medium|high` for planning before rendering. A simple layout
can use low complexity and high quality. Grok accepts quality and resolution
independently. Leaving both out lets the provider choose.

**Encoding and alpha.** Use `--background transparent` for alpha. With GPT,
choose PNG or WebP. With Banana 3, omit the format flag. For GPT JPEG or WebP
only, `--output-compression` accepts integers from 0 to 100 and requires an
explicit format. The suffix of `--out` alone cannot choose an encoder.
Inspect the alpha channel and check edges on both light and dark backgrounds.

## Generate images

### A poster with exact copy

Finalize the text first. Quote each string, assign its location and occurrence
count, and exclude other lettering. Use `--prompt-file` for long prompts.
For current facts, verify sources separately before supplying the text.

```bash
python3 scripts/openrouter_image.py generate --model sunburst \
  --prompt "竖版丝网印刷海报，靛蓝湖面上恰好三艘白帆船。顶部大标题“湖上来信”，下方“春日帆船展”，底部“4月12日 杭州”。每段只出现一次，不加其他文字。" \
  --aspect 3:4 --quality high --out output/poster.png --dry-run
```

Inspect digits, spacing, repeated characters, background signage and object
counts separately. For a single typo, try a focused edit using the exact old
and new text. Use deterministic typesetting for long or exact document text.

### Several drafts from one prompt

```bash
python3 scripts/openrouter_image.py generate --model muse \
  --prompt "One teapot to the left, side light, handle visible, empty wall on the right for a headline. One full-frame photograph without text." \
  --aspect 16:9 --resolution 768 --n 4 --output-format webp \
  --out output/tea.webp --dry-run
```

Use `--n` for variations on the same brief. A single Muse request can return
very similar compositions. For distinct directions, write one job per camera
angle, subject scale or layout. For a storyboard, give each shot its own
prompt. See [Muse prompting](references/muse-prompting.md) for selecting a
draft and editing it at a larger tier.

### A panoramic still

```bash
python3 scripts/openrouter_image.py generate --model banana \
  --prompt "A lakeside market at dawn. Boats on the left, bridge at center, stalls on the right. One continuous horizon and consistent light." \
  --aspect 21:9 --resolution 4K --out output/market.jpg --dry-run
```

For 8:1 or 1:8, describe connected zones and inspect seams, repetition and
cropping. A 21:9 test at 8K returned 12244×5248. Resolution labels describe
provider tiers. Inspect fine detail at delivery size before drawing conclusions.
See [Banana prompting](references/banana-prompting.md) for layouts and edits.

### Transparent assets and automatic alpha checks

```bash
python3 scripts/openrouter_image.py generate --model flare \
  --prompt "A single mint enamel teapot with a copper handle. Isolated on transparency, no ground or shadow." \
  --quality high --complexity low --background transparent \
  --output-format webp --out output/teapot.webp --dry-run
```

For every `--background transparent` output, the CLI checks real decoded
pixels, records dimensions, alpha range, transparent fraction, foreground
bounds and an estimate of internal openings, and saves a black/white proof.
Open `*.alpha-preview.png` to inspect halos and holes. Use the original file
for edits. A missing, empty, fully opaque or never fully clear alpha channel
fails the request while retaining the files and cost.

To check a local file without generating, run

```bash
uv run scripts/openrouter_image.py inspect --image product.png --require-transparent
```

Use `--compare-to original.png` to measure change or `--preview proof.png`
for a new side-by-side proof. See [transparent assets](references/transparent-assets.md)
for the exact checks, caveats and edge review.

### Animated GIFs

```bash
python3 scripts/openrouter_image.py generate --model flare \
  --prompt "Looping pixel art. A lighthouse beacon pulses in the night. Fixed camera and steady horizon." \
  --output-format gif --frame-count 4 --frame-duration-ms 100 \
  --out output/beacon.gif --dry-run
```

Both GPT 2.6 models accept GIF. Frame settings require explicit GIF output.
The API range is 2–64 frames and 20–2000 ms per frame. Providers can impose
narrower limits. Frames share a pixel budget. Start with aspect alone.
Decode and play the file to verify timing, visible motion and loop continuity.
If a still arrives, report the mismatch. SVG is unavailable on these routes.

## Edit or compose references

Use the approved base as image 1. Number other images in argument order and
state which supplies identity, product geometry, pose, setting or style.
Resolve conflicts explicitly. Name the change and the features to preserve.
Each call is stateless. For follow-ups, pass the last approved result again.
When a label or face drifts, return to that base and supply the original source.

```bash
python3 scripts/openrouter_image.py edit --model grok --image product.png \
  --prompt "Reframe the product into the left third of a wide banner. Extend the studio wall on the right. Preserve label, proportions and light direction." \
  --aspect 5:2 --resolution 2K --quality medium \
  --out output/banner.jpg --dry-run

python3 scripts/openrouter_image.py edit --model mai \
  --image product.png --image desk.png \
  --prompt "Image 1 controls the product shape, glaze and logo. Image 2 controls desk layout and lighting. Place one product on the desk with a soft contact shadow." \
  --aspect 4:3 --out output/composite.png --dry-run
```

For targeted edits use [Grok's reframing guidance](references/grok-prompting.md).
For a scene with several sources see [MAI composition](references/mai-prompting.md).
A higher reference limit alone cannot establish identity fidelity.

### Continue, branch or roll back a still

Start a session with a new `generate` or an initial `edit --image`. Each
successful turn saves a version and selects it as the next base. Use explicit
`--keep` rules for details the model should preserve on this branch.

```bash
uv run scripts/openrouter_image.py edit --session output/teapot --image product.png \
  --model flare --background transparent --output-format webp --quality high \
  --prompt "Change the enamel to cobalt blue." --keep "Keep the copper handle and margins."
uv run scripts/openrouter_image.py edit --session output/teapot \
  --prompt "Change only the lid knob to red." --keep "Keep the blue enamel."
uv run scripts/openrouter_image.py session output/teapot
```

The second edit automatically uses the first output, settings and preservation
rules. No server-side session is required. Use `--from-version v001` on an edit
to branch, or `session output/teapot --checkout v001` for a free rollback.
`--reset-keep` replaces old rules when combined with new `--keep` instructions.
One version holds one still. For several alternatives, use `--out` first.

Inspect the receipt against the parent and original, especially scale, crop,
lettering and identity. Use `--with-original` to add the original reference or
`--from-version original` to reapply accumulated changes from the source.
See [iterative editing](references/iterative-editing.md) for reference order,
cost accounting, version selection and recovery. The
[transparent editing check](evals/results/2027-01-02-transparent-sessions.md)
shows how a star and a daisy branched from the same version and how redrawing
from the original reduced accumulated scale changes in one product test.

### Mark an edit region

```bash
python3 scripts/openrouter_image.py edit --model sunburst \
  --image desk.png --markup circle.png \
  --prompt "Change only the circled mug to teal. Preserve the other objects and all lettering. Omit the annotation from the result." \
  --aspect 3:4 --quality high --out output/desk-edited.png --dry-run
```

Use a separate transparent PNG overlay matching the encoded dimensions of
image 1. Keep unmarked pixels transparent. The CLI checks the header and
alpha capability. Inspect the actual region and neighboring objects after
generation. Markup guides the edit without locking pixels. See the
[GPT guide](references/sunburst-flare-prompting.md) for additional examples.

## Batch jobs and recovery

Save one object per line in `prompts.jsonl`. Use `images` for ordered reference
paths and `markup` for a separate overlay. Use `aspect_ratio` for shape.
The other flags use underscore names, such as `output_format` and `frame_count`.

```json
{"name":"poster","model":"sunburst","prompt":"展览海报，标题“潮汐”","aspect_ratio":"3:4","quality":"high"}
{"name":"wide","model":"banana","prompt":"A long mountain ridge at sunrise","aspect_ratio":"21:9","resolution":"4K"}
```

```bash
python3 scripts/openrouter_image.py batch --input prompts.jsonl \
  --out-dir output/batch --dry-run
```

Use a fresh destination. The CLI validates all rows and reserves numbered
variants, extensions and metadata before the first paid call. An invalid
row stops preflight with its line number. Execution is sequential. Check
`batch-summary.json` after every run. Retry only selected failed jobs after
checking their charge status. Read [batch execution and recovery](references/batch.md)
for the field list, collision rules and partial failures.

## Inspect capabilities, results and costs

```bash
python3 scripts/openrouter_image.py models
python3 scripts/openrouter_image.py models --model muse
python3 scripts/openrouter_image.py models --live
python3 scripts/openrouter_image.py models --live --model muse
```

Local commands read [the supported models](scripts/models.json). Use
`models --live` to compare public parameters or inspect an endpoint's prices.
An untracked model can be inspected without enabling it for generation.
See [API controls](references/api.md) for discovery and route boundaries.
The [live application check](evals/results/2027-01-02-image-api.md) records
example dimensions, costs, edit results and observed limitations.

- Estimate using the current billing unit, references, detail settings and
  number of outputs. A dry run validates structure and produces no quote.
- Use actual paths from the sibling JSON or batch summary. Byte detection
  determines the suffix. A requested PNG path can become a JPEG. Reference
  MIME types also come from bytes. Keep the original bytes unless conversion
  is requested.
- Report the actual `usage.cost` once per request, including multi-output
  requests. Missing usage means unknown spend. Check spelling, counts,
  dimensions, requested alpha, preserved details and any motion before delivery.
- For HTTP 402 check credit, 404 check availability, 429 check rate and
  upstream quota, and 502 check provider status. Inspect activity after a
  timeout before retrying. The CLI never retries or switches models silently.
