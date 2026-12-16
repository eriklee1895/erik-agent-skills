---
name: seed-audio-gen
description: >
  用火山方舟豆包 Seed Audio 1.5 生成和编辑音频。用于场景音、广播剧、播客、多人音色参考、图片配音、
  无声视频看画拟音、已有视频重配对白和配乐、音频分轨或提取特定说话人、视频翻译配音和双语字幕。
  Use for performed audio scenes, video-to-audio Foley, multi-voice generation, stem separation and multilingual video dubbing.
---

# Seed Audio 1.5

只用 `doubao-seed-audio-1-5-261128`。根据交付目标，按需读取表中对应的场景指南。只要提示词时直接交付脚本。要求逐字长篇朗读、实时流式或 SSML 时优先用专用 TTS。纯器乐、纯环境声也可以生成，歌曲演唱另选能力。

| 目标 | 输入与选项 | 交付 |
|---|---|---|
| [从零创作声音](references/seedaudio-prompt-guide.md) | 提示词，可加 `--image` 或 1–6 个 `--voice` | 一条成品混音 |
| [保留画面，按新脚本配音或拟音](references/video-foley.md) | 提示词 + `--video`，可叠加 `--voice` | 混音，可带成片 |
| [保留已有声音，拆出人声、音乐、音效或组合](references/stem-separation.md) | 明确分轨要求 + `--separate`，输入一段 WAV/MP3 | 1–6 条独立音轨 |
| [保留原片说话人和节奏，换语言](references/video-dubbing.md) | `--dub` + `--target-language`，不传提示词 | 翻配音频，可带成片及源/目标字幕 |

每次调用只做一种任务。要可编辑的分轨成品，先生成混音，再把本地 WAV 交给 `--separate`。要从视频拆轨，先抽取音频。翻配不会修改画面口型。

## 执行

用 `uv run` 执行本技能的 `scripts/seed-audio-gen.py`。下例以技能目录为基准，实际从用户项目运行时将 `SA` 设为脚本绝对路径。输出默认在当前目录的 `seedaudio-output/`，可用 `-o` 指定。

开通方舟模型后配置 `ARK_API_KEY`。依次读取进程环境、当前目录 `.env`、`~/.volcengine.env`。不要输出密钥。`--dry-run` 可离线检查请求，隐藏本地媒体内容和地址查询串，仍会显示提示词。

```bash
SA=scripts/seed-audio-gen.py
uv run "$SA" '[0s:12s] 雨声持续，钢琴轻弹。[1s:2s] 门铃响两下。女声压低声音说[3s:6s]“这趟车，只在雨天来。”句末远处传来车轮摩擦声。' \
  --include subtitles.srt --include subtitles.jsonl

uv run "$SA" '店主 @音频1 笑着问：“还喝老样子？” 客人 @音频2 喘着气说：“这次，来两杯。”最后瓷杯碰响。' \
  --voice speaker://zh_female_vv_uranus_bigtts --voice ./guest.wav

uv run "$SA" '旁白 @音频1 轻声说：“你看，这块表还在走。”手指接触表壳时响一声短促的金属轻擦，远处钢琴渐弱。' \
  --video "$VIDEO_URL" --voice ./narrator.mp3 --include video_url --include subtitles.srt

uv run "$SA" '输出三轨。第一轨全部对白和呼吸，第二轨纯背景音乐，第三轨环境声和动作音效。' \
  --separate ./mix.wav --sample-rate 48000

uv run "$SA" --dub "$VIDEO_URL" --target-language ja --term '月港=月の港' --term 'Mira' \
  --dialogue-enhancement medium --include video_url --include subtitles.srt --include subtitles_source.srt

uv run "$SA" --dub "$VIDEO_URL" --target-language ja --custom-subtitle "$JA_SRT_URL" --include video_url
```

## 编排规则

- **生成**。保留用户原台词，明确说话人、情绪变化、动作材质、远近、音乐进出和留白。单条提示词最多 10,000 字符。长稿用 `--prompt-file script.txt`。单次上限 360 秒，时长写进脚本，按实际文件验收。
- **声音**。`--voice` 按传入顺序绑定 `@音频1` 到 `@音频6`。本地 WAV/MP3、HTTP(S)、`speaker://音色ID`、`file://file-v-…` 可混排。每段 2–30 秒、≤15 MB。只用获授权的声音。查本地音色用 `uv run "$SA" --list-speakers --filter scene=视频配音 --sort heat`，不要整份读取 `speakers.json`。
- **画面**。图片单独搭配文本。视频可搭配音色，直接描述声音，不写 `@视频`。视频与外部字幕只接受公网 HTTP(S) 或已授权 `tos://bucket/key`。不自动上传本地视频或字幕。
- **翻配**。中、英文源片可选 30 个目标语言代码。自动翻译可附术语和热词。已有审校稿则传目标语 UTF-8 SRT，跳过翻译，此时不要索取任何字幕或传术语。
- **分轨**。输入 2–360 秒、≤90 MB。用可听见的特征和原句定位，写明每条轨要留下的内容。返回顺序可能变化，用 `files[].type` 与 `description` 对轨，多个 `speaker` 并不冲突。

## 交付与复核

默认 WAV 44.1 kHz，视频工程按需加 `--sample-rate 48000`。需要视频一定加 `--include video_url`。需要字幕逐种重复 `--include`。每次生成的 JSON 列出本地 `files` 和 `result.meta.json` 路径。先查 `error`，再核对文件数量、时长、台词、音画同步、漏音和削波。只检查了文件时明确说明听感尚未验收。

批量用 `--batch @jobs.json --concurrency 3`，上限 5。同步长任务可能运行十几分钟。限流由脚本退避重试，保持原进程，不要并行补发。失败时查 `attempts`、`retries`、请求 ID 和已下载文件，只处理失败项。若有 `resume_downloads`，运行 `uv run "$SA" --resume-downloads "$JOB_DIR"`，其中 `JOB_DIR` 取该字段的值。

## 按需阅读

- [角色一致性](references/voice-cloning-and-consistency.md)涵盖母版、音色注册和跨集检查。[音色速查](references/speakers.md)提供试听。
- [接口与运行手册](references/ark-api.md)列出输入规格、语言代码、输出选项、批量 JSON、计费、重试及官方依据。
