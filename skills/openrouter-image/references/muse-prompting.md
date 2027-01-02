# Meta Muse Image 2 (`muse`)

Use `meta/muse-image-2` for layout alternatives, illustration drafts or
reference-guided edits. Specify one complete composition per output. For a
storyboard, use one job per shot and `n` for alternatives to that shot.

## Choose the request

| Control | Supported settings |
|---|---|
| `--resolution` | 512, 768, 1K, 1.5K, 2K, 2.5K, 3.5K, 4K |
| `--aspect` | Default 1:1. Check `models --model muse` for the full set. No auto aspect. |
| `--size` | Explicit pixels alone. Check the returned dimensions. |
| `--output-format` | png, jpeg, webp |
| `--n` | 1–10 outputs |
| `--image` | Up to ten references in argument order |

The CLI exposes no seed, quality, background, compression or planning control
for Muse. PNG can hold alpha, but choosing PNG alone cannot request a cutout.
Use a compatible model if the user needs transparency and permits a switch.

## Explore a composition

Describe a single frame with subject placement, camera position, lighting,
palette and negative space. For variation, specify the features that may change.
Keep the critical constraints fixed across the options.

```bash
python3 scripts/openrouter_image.py generate --model muse \
  --prompt "One ceramic teapot on the left of a pale oak table, handle visible. Keep the right half empty for a headline. Vary the viewing angle and side lighting. One full-frame photograph, no typography." \
  --aspect 16:9 --resolution 768 --n 4 --output-format webp \
  --out output/tea.webp --dry-run
```

Review silhouette, viewing angle, crop and room for copy before checking fine
detail. To compare several distinct layouts reliably, write a separate brief
for each. A multi-output request can yield near-duplicates.

## Edit a selected draft

Read the actual paths from `outputs` and pass the chosen file as reference 1.
Keep the delivery aspect explicit. For a series, name the character or product
features shared across shots, then describe the new pose, scene or camera.
Use additional references only to clarify a specific detail.

```bash
python3 scripts/openrouter_image.py edit --model muse --image product.png \
  --prompt "Move the key light to camera left. Keep the teapot silhouette, handle direction, glaze, camera angle and empty right half unchanged." \
  --aspect 16:9 --resolution 2K --output-format png \
  --out output/tea-relit.png --dry-run
```

Compare the new result with the approved base. An edit at a larger tier can
redraw edges and lettering. Return to the approved image when details drift.

## Observed variation

In a [poster check](../evals/results/2027-01-02-image-api.md), one 768-tier
request returned four 576×768 WebPs with nearly the same arrangement.
Separate overhead and close-up prompts produced visibly different layouts.
Those prompts omitted the ban on extra lettering and both added small text.
Repeat the full copy constraints in every job. A follow-up PNG edit changed
only the intended sail color among three boats, with some texture drift.

## Budget and evidence

Check the [provider endpoint](https://openrouter.ai/api/v1/images/models/meta/muse-image-2/endpoints)
and [model page](https://openrouter.ai/meta/muse-image-2) before estimating.
When charged per output, four candidates cost four times the unit price.
Check whether the tier affects pricing before choosing a smaller canvas to save
money. Use the receipt for the whole request to verify actual spend.
