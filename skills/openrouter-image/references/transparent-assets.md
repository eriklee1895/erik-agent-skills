# Transparent assets and local inspection

Use for product cutouts, UI assets, stickers and transparent reference edits.
Run with `uv run scripts/openrouter_image.py` to use the declared Pillow dependency,
or use Python 3.12+ with Pillow installed. No account or network call is needed
to inspect existing files.

## Request alpha explicitly

| Deliverable | Controls |
|---|---|
| Transparent PNG | `--model sunburst --background transparent --output-format png` |
| Transparent WebP | `--model flare --background transparent --output-format webp` |
| Transparent Banana 3 output | `--model banana --background transparent --resolution 1K` |

Both GPT tiers accept PNG or WebP. Leave encoding unset on Banana 3.
Muse, Grok, MAI 2.6 and Banana 2.1 lack the background control here.
For each source identify what should remain visible, whether shadows belong
to the subject and which holes should remain clear. For glass or hair,
preserve partial opacity. Do not ask the model to draw a transparency grid.

```bash
uv run scripts/openrouter_image.py edit --image product.png --model banana \
  --prompt "Isolate the enamel kettle. Keep the entire handle, its open center, copper reflections and original silhouette. Remove the surface and cast shadow. No backdrop." \
  --aspect 1:1 --resolution 1K --background transparent \
  --out output/kettle.png --dry-run
```

For follow-ups, keep the original alpha-bearing file. Never use a flattened
preview as the next reference. See [iterative editing](iterative-editing.md).

## Verify the pixels

Every explicit transparent request automatically reviews **each output**.
Open the corresponding `*.alpha-preview.png` to see the same asset on white
(left) and black (right). The preview is downscaled to at most 768 pixels per
side per panel. Inspect the original at delivery scale for thin edges.

To check an existing asset locally, choose a fresh path for the optional proof.

```bash
uv run scripts/openrouter_image.py inspect --image output/kettle.png \
  --require-transparent --compare-to product.png --preview output/check.png
```

The local command prints JSON. It exits nonzero on decoding errors or a failed
requested alpha check. Omit `--require-transparent` for an ordinary still.
In a paid request the same report appears under `reviews` in the sibling JSON
and batch summary. Failed checks retain original bytes, paths and reported
cost. They never trigger a retry or advance the current session version.

| Measurement | Interpretation |
|---|---|
| `format`, `mode`, `width`, `height` | Actual decoded properties |
| `alpha.present`, `min`, `max` | Alpha channel or palette transparency and observed range on a 0–255 scale |
| `fully_transparent_ratio`, `partial_ratio` | Fractions with alpha 0 and alpha 1–254, respectively |
| `foreground_bbox` | Left, top, right, bottom at alpha ≥128. Right and bottom are exclusive. May be null for faint subjects. |
| `foreground_touches_edge` | Check for unintended cropping. Full-bleed assets may legitimately touch an edge. |
| `enclosed_clear_ratio_estimate` | Approximate fraction below alpha 128 enclosed by foreground on a grid up to 256 px. Check missing holes visually. |
| `comparisons` | Differences against an explicit reference or the session parent and original |

Strict transparent delivery requires a visible subject and at least one fully
clear pixel. Missing alpha, all-opaque, entirely invisible or uncleared
backgrounds fail. A single clear pixel cannot prove a clean cutout. No
minimum area percentage is applied. An almost opaque channel may top out at
254, so the partial fraction alone is a poor measure of edge softness.

## Check edges before delivery

1. On black, look for light halos and leftover pale surfaces. On white, check
   dark outlines and shadows. Look through handles, gaps and internal openings.
2. Compare the silhouette, placement and scale with the approved source. Check
   reflections, hair and glass at 100%. A clean alpha range cannot detect a
   printed checkerboard inside an otherwise transparent asset.
3. For a failed cutout, return to the last good source. Name the missed region
   and specify the intended shadow. If exact preserved pixels are required,
   use deterministic masking or compositing with the original material.
