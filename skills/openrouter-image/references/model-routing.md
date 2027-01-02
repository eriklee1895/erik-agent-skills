# Choosing among the supported image models

Use the requested model if it can satisfy the brief. For requests without a
model preference, identify the hard constraints first. If several candidates
fit, use the one suited to the most important review criterion.

## Decisions that change the model

| User requirement | Choice | What to verify |
|---|---|---|
| A layout with several verbatim strings | `sunburst`, or `flare` for iterations | Every character, punctuation, line break and occurrence |
| A blinking icon or looping beacon | `flare` or `sunburst` with GIF output | Frame count, timing and visible motion |
| A transparent product with WebP delivery | GPT with explicit WebP | Actual encoding and alpha around the subject |
| An 8:1 header or 1:8 vertical strip | `banana` | Returned dimensions, seams and subject count |
| Four 768-tier drafts from one brief | `muse` with `--n 4` | Composition, negative space and consistency |
| Several 4K-tier candidates in one call | `muse` | Output count, cost and actual dimensions |
| A 5:2 reframe with separate quality control | `grok` | Subject scale, crop and new background continuity |
| Composition from an approved base and four source images | `mai` | Which reference controls each detail |
| More than ten references | GPT up to 16, Banana up to 14 | Reference order and visible conflicts |

A requested combination may have no match. For example, Banana accepts 8:1
but returns one image per call. To produce four such alternatives, plan four
jobs with distinct names and include all four calls in the estimate. If the
user requires one call, explain the conflict before changing the aspect.

## Version pins

| Short name | Exact ID | Compatibility behavior |
|---|---|---|
| `banana-2.1` | `google/gemini-nano-banana-2.1` | Up to 4K, no background control |
| `sunburst-2.5` | `openai/gpt-image-2.5-sunburst` | Stills without complexity or markup |
| `flare-2.5` | `openai/gpt-image-2.5-flare` | Stills without complexity or markup |

`banana-3` and `nano-banana-3` resolve to `banana`. The CLI accepts the full
ID of any supported model. Pin full IDs in a benchmark or a long-lived job
file. Check [the API guide](api.md) before changing the catalog.

## Comparing visual results and costs

Hold prompt, references and delivery aspect constant. Match the intended
viewing size while reviewing. If quality or resolution settings differ,
record them with the comparison. Do not infer a stable ranking from one run.
For Muse selection and follow-ups, read [the Muse guide](muse-prompting.md).

For an estimate, inspect the live endpoint's billing units. Count outputs
for per-image pricing. For token pricing, include prompt, references, quality
and output size and give a range when usage is uncertain. For a completed
multi-output call, count the request's reported cost once. Sum known job
costs separately from jobs with unknown charges.
