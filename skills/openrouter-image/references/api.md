# Image API controls and catalog maintenance

These rules cover buffered `POST /api/v1/images` calls. The
[Image API guide](https://openrouter.ai/docs/guides/overview/multimodal/image-generation)
and [request schema](https://openrouter.ai/docs/api/api-reference/images/generate-an-image)
describe global fields. The [model catalog](https://openrouter.ai/api/v1/images/models)
and individual provider endpoints narrow them. Checked 2027-01-02.

## Size, detail and format

- Use `--aspect` for shape and, where available, `--resolution` for a
  case-sensitive tier. The CLI defaults to 1:1 on routes with aspect control.
  `--quality` is independent. Use `models --model ALIAS` to check allowed values.
- For explicit pixels use `--size 2048x1152` alone. The CLI omits the default
  aspect and rejects mixing pixel dimensions with aspect or resolution. It
  accepts pixels for Muse, GPT and MAI.
  GPT edges must be multiples of 16 and the long edge at most three times
  the short edge. Providers may clamp, reinterpret or reject dimensions,
  especially for Muse, MAI and large GIFs. Verify actual pixels.
- Use `--output-format` only if listed. Use PNG or WebP with transparent
  backgrounds when encoding can be selected. On Banana 3, request
  `--background transparent` without forcing the encoding. Verify real alpha.
- GPT compression accepts 0–100 with explicit JPEG or WebP. GPT 2.6 supports
  [GIF frame timing, markup and complexity](sunburst-flare-prompting.md).
  None of the selected endpoints exposes a seed control.
- The CLI saves buffered `data[].b64_json` locally. OpenRouter also documents
  signed URL responses, streaming and provider-specific options. This CLI
  leaves response format at the inline default and exposes only the OpenAI
  complexity passthrough. It has no generic tools, search, layer decomposition,
  mask, SVG or streaming flag. Treat `markup` as visual guidance.

## Checking a release

```bash
python3 scripts/openrouter_image.py models --live
python3 scripts/openrouter_image.py models --live --model google/gemini-nano-banana-3
python3 scripts/openrouter_image.py models --model banana
```

1. The first command compares public `supported_parameters` with
   [models.json](../scripts/models.json). `untracked` includes older models
   outside this shortlist. `missing` lists local IDs absent upstream.
   `changed` shows the remote parameter objects that differ.
2. The second command reads the endpoint record for any full ID, including
   IDs outside the shortlist. Check each provider's parameters, passthrough
   allowlist, availability and prices. A 404 is grounds to stop using that ID.
   The global comparison cannot detect changed provider options or API fields
   outside the model descriptors.
3. For a supported addition, copy only the confirmed ID and shared parameter
   descriptors into the local catalog. Review defaults and guide-specific
   controls separately. Preserve version pins. Update routing, examples and
   tests together. Never automatically route a job to a newly listed model.
4. Run `python3 -m unittest discover -s tests` and dry-run representative
   generation, edit and batch requests. Only real provider results establish
   encoding, frame behavior, quality and cost.

## Error handling

Check billing for HTTP 402, availability for 404, and rate or provider quota
for 429. A 502 may originate upstream. Check activity before retrying a timeout
or a request with unknown cost. See [batch recovery](batch.md).
