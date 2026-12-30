# Skills

[English](README.md) | [简体中文](README.zh-CN.md) · [Repository home](../README.md)

Browse all **23 skills**: [Writing (4)](#writing), [Media (13)](#media), and
[General Utilities (6)](#general-utilities). Each name opens its `SKILL.md`,
with usage instructions, requirements, and supporting references.

## Writing

| Skill | Purpose |
| --- | --- |
| [markdown-article-to-feishu-doc](./markdown-article-to-feishu-doc/SKILL.md) | Convert local Markdown into a structured Feishu document with media and Mermaid support. |
| [feishu-html-diagram](./feishu-html-diagram/SKILL.md) | Create high-fidelity, animated, or interactive diagrams inside Feishu Docx using HTML5 blocks when Mermaid, whiteboards, tables, or images are too restrictive. |
| [feishu-whiteboard-diagram](./feishu-whiteboard-diagram/SKILL.md) | Create, restyle, or review editable, document-quality architecture and process diagrams in Feishu Docx as native whiteboards (SVG / DSL / Mermaid), with fact-preserving editorial composition and evidence gates. |
| [wechat-article-fetcher](./wechat-article-fetcher/SKILL.md) | Extract a WeChat article into structured Markdown and local assets for research or reuse. |

## Media

| Skill | Purpose |
| --- | --- |
| [article-illustration](./article-illustration/SKILL.md) | Create article covers, inset illustrations, diagrams, infographics, and visual dividers. |
| [gpt-image-2](./gpt-image-2/SKILL.md) | Generate, edit, and batch-create raster images with OpenAI's gpt-image-2 model. |
| [gpt-image-api](./gpt-image-api/SKILL.md) | Generate and edit images with GPT Image 2.6 Flare/Sunburst, including native looping GIFs, SVG output, markup edits, streaming, and batches; inspect actual animation frames and timing. |
| [openrouter-image](./openrouter-image/SKILL.md) | Generate and edit still images through OpenRouter with GPT Image 2.6 Sunburst/Flare, Nano Banana 2.1, Grok Imagine Image 2.0, and MAI-Image-2.6; model-specific guides cover prompting, reference edits, complexity, and route limits. GPT GIF/SVG output is not yet exposed on this route. |
| [seedream-image-gen](./seedream-image-gen/SKILL.md) | Generate and edit with Seedream 5.5: multilingual typography, precise edits, native transparent PNGs, reference fusion, and layers with rich-text OCR. |
| [animated-image-gen](./animated-image-gen/SKILL.md) | Create animated WebP and GIF from text, references or existing frames, using Seedream 5.0 Pro, scoped creative templates, local captions and motion, and decoded timing/alpha checks. |
| [avatar-creator](./avatar-creator/SKILL.md) | Create static avatar images, distinct-character families, same-character sets, and fixed Seedance GIF/MP4 animations. Uses available image tools; animation requires Ark credentials, uv, and ffmpeg with no other skill dependency. Does not build interactive 3D runtimes. |
| [live-avatar-3d](./live-avatar-3d/SKILL.md) | Turn a character image into a no-build interactive 3D browser avatar with orbit, gestures, and optional local microphone mouth motion. |
| [seedance-video-gen](./seedance-video-gen/SKILL.md) | Generate, edit, and extend videos with Seedance 2.5 standard (default, including 4K output) or explicitly requested flash, using text, images, or multimodal references. |
| [volcengine-bigmusic-bgm](./volcengine-bigmusic-bgm/SKILL.md) | Generate 30–120 seconds of instrumental music with BigMusic v5.0 using a target duration or ordered sections. |
| [volcengine-tts](./volcengine-tts/SKILL.md) | Generate multilingual voiceovers with Doubao SeedTTS 3.0, expressive tags, pronunciation rules and word timestamps. |
| [volcengine-transcribe](./volcengine-transcribe/SKILL.md) | Transcribe audio/video to text with Volcano Engine's speech recognition and generate SRT/VTT subtitles; speaker diarization and ffmpeg video extraction built in. |
| [seed-audio-gen](./seed-audio-gen/SKILL.md) | Create audio scenes, standalone BGM or timed scores up to six minutes with Seed Audio 1.5, score video with up to six voice references, separate up to six stems, or dub Chinese and English videos into 30 target languages. |

For avatars, `avatar-creator` produces images, image sets, and looping GIF/MP4
assets. `live-avatar-3d` builds interactive 3D characters. Choose by the output
you need; the two skills can use the same character reference image.

## General Utilities

| Skill | Purpose |
| --- | --- |
| [deepseek-web-search](./deepseek-web-search/SKILL.md) | Search and fetch pages through DeepSeek's Search/Fetch APIs, with measured guidance for official-source ranking, localization traps, and fetch coverage gaps. |
| [macos-disk-deep-scan](./macos-disk-deep-scan/SKILL.md) | Explicit-only, read-only macOS developer disk audit: bounded scans, process/Git checks, and exact-path cleanup advice without deletion. |
| [notion-cli](./notion-cli/SKILL.md) | Operate Notion through a guarded helper around the official `ntn` CLI. |
| [volcengine-doc-fetcher](./volcengine-doc-fetcher/SKILL.md) | Fetch official Volcano Engine documentation as clean Markdown. |
| [volcengine-web-search](./volcengine-web-search/SKILL.md) | Search the web and images through Volcano Engine's search API, with strong Chinese-language coverage. |
| [x-search](./x-search/SKILL.md) | Read X posts, Articles and threads, discover AI highlights, compare discussion volumes and check regional trends using the official X API. |

## Install a skill

Use any skill name from the list above:

```bash
npx skills add eriklee1895/erik-agent-skills --skill gpt-image-api
```

To install the whole collection, use `npx skills add eriklee1895/erik-agent-skills --all`.
See the [installation guide](../docs/installation.en.md) for installation scope
and agent-specific options. Runtime tools and service credentials are configured
according to each skill's instructions.
