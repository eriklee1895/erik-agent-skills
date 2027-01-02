# Iterative editing and branches

Use a local session for a sequence of related stills. Each paid call is
independent. The CLI supplies the selected image, settings and an explicit
preservation list. It never sends a transcript. Keep an individual request
with `--out` for one-off edits or multiple candidates.

## Start from an asset

Run these examples from the skill directory. Each edit uses the last successful
version by default. Add `--dry-run` for local preflight on any generation or
edit. Dry runs do not create a version, so a real parent must already exist
before preflighting a continuation.

```bash
uv run scripts/openrouter_image.py edit --session output/teapot \
  --image product.png --model flare --aspect 1:1 --quality high \
  --output-format webp --background transparent \
  --prompt "Change only the enamel body, lid and spout to cobalt blue." \
  --keep "Preserve the copper handle, trim, camera angle and margins."

uv run scripts/openrouter_image.py edit --session output/teapot \
  --prompt "Make only the lid knob a red ball." --keep "Keep the blue enamel."

uv run scripts/openrouter_image.py edit --session output/teapot \
  --prompt "Add one small white star on the front." --keep "Keep the red knob."
```

For a new composition, start with `generate --session DIR` instead. Use a new
directory for each independent asset. One version holds one still. To explore
multiple candidates, first use `--out` with `--n`, choose a file from the
returned paths, then start an edit session with that file.

## Inspect, switch and branch

```bash
uv run scripts/openrouter_image.py session output/teapot
uv run scripts/openrouter_image.py session output/teapot --checkout v002
uv run scripts/openrouter_image.py edit --session output/teapot --from-version v002 \
  --prompt "Add one small white daisy with a gold center." --keep "Keep the red knob."
```

The checkout changes only the selected base and costs nothing. An explicit
`--from-version` works without a checkout. After three successful edits, the
daisy becomes v004 with v002 as its parent. The star stays in v003. Failed
versions consume a number but never become the base. Inspect the last output
before continuing. A successful pixel check cannot establish user approval.

## What travels to the next call

- **Image order.** The first edit requires `--image`. On a continuation the
  parent is automatically image 1. Additional `--image` arguments follow in
  order. Use `--with-original` to insert the original as image 2 when distinct.
  Describe what each source controls. Other references and `--markup` only
  apply to the current call. Version directories preserve local copies.
- **Settings.** The same model inherits aspect or pixel size, background,
  quality, resolution, format, compression and complexity where set. Explicit
  options override them. A pixel size replaces aspect and resolution. Either
  tier or aspect replaces an inherited pixel size. Changing the format clears
  inherited compression. A different model keeps shape and background while
  dropping model-specific detail and encoding controls. Resolve incompatible
  requirements before paying. For example, a transparent parent cannot be
  carried unchanged to a model without background control.
- **Instructions.** Use a short change prompt per turn. Each repeatable
  `--keep` is appended to this request and inherited down this branch.
  Use `--reset-keep` with replacement rules when prior requirements change.
  Past change prompts stay in history. Only the image and explicit preservation
  rules carry those edits forward.
- **Original.** For an imported asset, `original` is a snapshot of the first
  source of the first successful edit. For generation it is the first output.
  `--from-version original` starts from those pixels with the initial successful
  settings and an empty preservation list. Restate every intended change.

## Recover from drift

1. Compare `reviews[].comparisons.parent` and `.original` in the version receipt.
   For matching dimensions, `foreground_iou` measures intersection over union
   of alpha ≥128 masks when both images support it. A larger value means more
   overlap. `mean_alpha_change` measures normalized mean absolute alpha change.
   Opaque images lack a meaningful alpha silhouette. `mean_rgb_change` uses
   normalized absolute RGB differences on a neutral matte at up to 256 px.
   Different dimensions are reported without resampling to force a match.
2. Check identity, product geometry, exact copy, transparency and crop yourself.
   Small per-turn changes can accumulate. An intentional reframe may have low
   overlap. No score automatically rejects a creative change.
3. If a detail drifts, use the last approved version plus `--with-original`.
   For conflicting shapes, explicitly state which source controls structure.
   For accumulated placement drift, return to the original and consolidate the
   edits into one prompt. For several similar objects, use GPT 2.6 with a fresh
   transparent PNG `--markup` overlay aligned to image 1.

```bash
uv run scripts/openrouter_image.py edit --session output/teapot --from-version original \
  --prompt "Retain the exact silhouette, placement and wide margins. Make the enamel blue and the knob red. Add one small white daisy on the body. Keep the copper handle and trim."
```

## Files and interruptions

`session.json` contains the current version, original path, parent links,
instructions, settings, reference paths, status, known cost across all branches
and the count of attempts with unknown cost. Each `vNNN/` stores its image,
sibling JSON, new input snapshots and any transparency proof. Receipt requests
can include source bytes. Keep the session private. Copy the entire directory
to move it and use relative paths from the manifest.

One writer holds `.writing` during execution. After an interrupted process,
verify that no writer is active and check provider activity and any saved
receipt before clearing a stale lock. A pending attempt may have been billed.
Never replace an existing version or retry an uncertain call automatically.
