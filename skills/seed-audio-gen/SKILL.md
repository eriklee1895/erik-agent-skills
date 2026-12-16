---
name: seed-audio-gen
description: >
  用火山方舟豆包 Seed Audio 1.5 生成 BGM、独立背景音乐、解说配乐、片头片尾、按时间轴卡点的纯器乐、
  场景音、广播剧、播客与纯音效，支持多角色音色参考、
  图片配音、视频拟音与重新配音、音轨分离、提取人声或背景音乐、视频翻译配音和双语字幕。
  逐字长篇朗读、SSML 和实时流式场景优先用专用 TTS。
  Use for instrumental background music, video scoring, Foley, multi-voice scenes, stem separation and multilingual dubbing.
---

# Seed Audio 1.5

## 场景速查

按用户要的成品选一行，先读对应的 Reference，再按示例替换文案、文件和语言。只要提示词时直接交付声音脚本，跳过模型调用。

所有场景共用 [`scripts/seed-audio-gen.py`](scripts/seed-audio-gen.py)，固定模型 `doubao-seed-audio-1-5-261128`。在技能目录下设 `SA=scripts/seed-audio-gen.py`。从用户项目执行时，把 `SA` 设为本技能脚本的绝对路径，素材路径相对当前工作目录。

### BGM 与纯音乐

| 场景 | 先读 Reference | CLI 示例 |
|---|---|---|
| **独立 BGM、口播与解说配乐** | [bgm-and-instrumental.md](references/bgm-and-instrumental.md#独立配乐与旁白留白) | `uv run "$SA" '60 秒无人声纯器乐。木琴短句与轻鼓交替，给解说留白，无音效。'` |
| **片头、片尾、转场短音乐** | [bgm-and-instrumental.md](references/bgm-and-instrumental.md#片头片尾与转场) | `uv run "$SA" '8 秒纯器乐片头，钢琴三音上行，末两秒自然收束。无人声，无音效。'` |
| **按分镜时间轴卡点** | [bgm-and-instrumental.md](references/bgm-and-instrumental.md#按分镜卡点) | `uv run "$SA" --prompt-file score.txt --sample-rate 48000` |
| **长篇阅读、冥想或循环配乐** | [bgm-and-instrumental.md](references/bgm-and-instrumental.md#长篇与循环) | `uv run "$SA" --prompt-file reading.txt --format wav` |
| **按已有视频画面配乐** | [bgm-and-instrumental.md](references/bgm-and-instrumental.md#根据画面配乐) | `uv run "$SA" '纯器乐配乐，远景弦乐展开，近景只留钢琴。无人声，无拟音。' --video "$VIDEO_URL" --include video_url` |

只需独立音乐轨时省略 `--include video_url`。只需雨声、脚步等非音乐声源时选下方的纯音效场景。

### 已有音频或视频

| 场景 | 先读 Reference | CLI 示例 |
|---|---|---|
| **音轨分离** · 拆人声、音乐、音效 | [stem-separation.md](references/stem-separation.md) | `uv run "$SA" '输出三轨，分别为全部对白、背景音乐、环境与动作音效。' --separate mix.wav` |
| **提取指定说话人** · 单独导出角色台词 | [stem-separation.md](references/stem-separation.md#按台词拆出六条独立人声) | `uv run "$SA" '只提取说“楼下收到！”的人的全部台词。' --separate mix.mp3` |
| **换配乐前拆轨** · 保留对白与现场声 | [stem-separation.md](references/stem-separation.md#按剪辑目的分轨) | `uv run "$SA" '输出两轨，第一轨合并对白和音效，第二轨仅保留音乐。' --separate mix.wav` |
| **视频翻译配音** · 翻成日语并输出成片 | [video-dubbing.md](references/video-dubbing.md#自动翻译与双语审校) | `uv run "$SA" --dub "$VIDEO_URL" --target-language ja --include video_url` |
| **按审定字幕配音** · 已有日语 SRT | [video-dubbing.md](references/video-dubbing.md#用审定的目标语-srt-配音) | `uv run "$SA" --dub "$VIDEO_URL" --target-language ja --custom-subtitle "$JA_SRT_URL" --include video_url` |
| **视频拟音** · 给静音画面补声音 | [video-foley.md](references/video-foley.md#先标动作再写声音) | `uv run "$SA" '杯子落桌时一声闷响，远处持续有雨声。' --video "$VIDEO_URL" --include video_url` |
| **视频重新配音** · 新台词与指定音色 | [video-foley.md](references/video-foley.md#指定旁白与音乐进出) | `uv run "$SA" '@音频1 轻声说：“表还在走。”' --video "$VIDEO_URL" --voice narrator.wav --include video_url` |

### 从文案、图片或音色创作

| 场景 | 先读 Reference | CLI 示例 |
|---|---|---|
| **场景音、广告、播客** · 人声与音效混音 | [seedaudio-prompt-guide.md](references/seedaudio-prompt-guide.md) | `uv run "$SA" '门铃响两下。女声轻声说：“请进。”钢琴渐入。' --include subtitles.srt` |
| **纯音效、环境声** | [seedaudio-prompt-guide.md](references/seedaudio-prompt-guide.md#用时间轴控制节奏) | `uv run "$SA" '[0s:12s] 雨打铁皮屋顶，最后两秒渐弱。无人声，无音乐。'` |
| **图片配音** · 按人物特征选声 | [seedaudio-prompt-guide.md](references/seedaudio-prompt-guide.md) | `uv run "$SA" '画中人笑着说：“好久不见。”' --image portrait.jpg` |
| **多人对白、跨集音色复用** | [voice-cloning-and-consistency.md](references/voice-cloning-and-consistency.md) | `uv run "$SA" '@音频1 问：“到了吗？” @音频2 答：“快了。”' --voice a.wav --voice b.mp3` |
| **长篇广播剧、有声书** · 读取时间轴脚本 | [seedaudio-prompt-guide.md](references/seedaudio-prompt-guide.md#长稿和时长控制) | `uv run "$SA" --prompt-file chapter.txt --include subtitles.jsonl` |
| **查找预置音色、试听** · 本地查询 | [speakers.md](references/speakers.md) | `uv run "$SA" --list-speakers --filter scene=视频配音 --sort heat` |

需要逐字长篇朗读、实时流式或 SSML 时优先用专用 TTS。歌曲演唱另选能力。

## 容易混淆的任务

- **视频拆轨**。先用 `ffmpeg -i film.mp4 -map 0:a:0 -vn -ar 44100 -c:a pcm_s16le mix.wav` 抽取音频，再按上表执行 `--separate`。从零创作并交付分轨时，先生成混音，再以生成的 WAV 为输入拆轨。
- **视频翻译与重配**。翻译原片对白用 `--dub`，只传视频和翻配选项。根据画面写新台词或补音效用 `--video`，必须有提示词，可加音色。提示词里不用写 `@视频`。两者都要加 `--include video_url` 才会返回成片。翻配不会改变画面口型。
- **双语字幕**。自动翻配支持中英文源片和 [30 个目标语言代码](references/ark-api.md#语言)。要同时拿到译文和原文 SRT，可用下方命令。若传入审定的 UTF-8 SRT，则跳过翻译，不能同时指定术语或请求字幕输出。

```bash
uv run "$SA" --dub "$VIDEO_URL" --target-language ja --term '月港=月の港' --term 'Mira' \
  --dialogue-enhancement medium --include video_url \
  --include subtitles.srt --include subtitles_source.srt
```

## 调用与交付

- **运行前**。生成需要 `ARK_API_KEY`，依次读取进程环境、当前目录 `.env`、`~/.volcengine.env`。不要输出密钥。加 `--dry-run` 可离线检查请求，预览仍会显示提示词。视频与外部 SRT 使用公网 HTTP(S) 或已授权的 `tos://bucket/key`，脚本不自动上传本地视频或字幕。
- **创作**。保留原台词，把表演、音乐、动作与留白写入提示词。单次最多 10,000 字符、360 秒，时长以实际文件为准。图片只搭配文本。`--voice` 按顺序绑定 `@音频1` 至 `@音频6`，可混用本地 WAV/MP3、HTTP(S)、`speaker://音色ID` 和 `file://file-v-…`。每段 2–30 秒、≤15 MB，只用获授权的声音。查音色用上表的本地命令，避免整份读取 `speakers.json`。
- **分轨**。输入一段 2–360 秒、≤90 MB 的 WAV/MP3，最多输出 6 轨。用可听见的特征和原句定位。根据 `files[].type` 与 `description` 识别音轨，返回顺序可能变化。
- **交付**。默认 WAV 44.1 kHz，视频工程按需加 `--sample-rate 48000`。默认输出到当前目录的 `seedaudio-output/`，用 `-o` 改路径。先查 JSON 的 `error`、`files` 和 `result.meta.json`，再核对时长、台词、同步、漏音和削波。只做文件检查时说明听感尚未验收。

## 批量与故障恢复

先读 [ark-api.md](references/ark-api.md#批量与重试) 了解批量 JSON、计费和重试规则。

| 场景 | CLI 示例 |
|---|---|
| 批量生成或同片多语翻配，每种语言单独一项 | `uv run "$SA" --batch @jobs.json --concurrency 3` |
| 只补下载缺失文件，`JOB_DIR` 取结果里的 `resume_downloads` | `uv run "$SA" --resume-downloads "$JOB_DIR"` |

默认并发 3，上限 5。按 Ctrl-C 会停止等待中的提交与重试，已发送的请求仍可能完成并计费。长任务可能运行十几分钟。限流时等原进程自动重试，避免重复提交。最终失败时查 `attempts`、`retries`、请求 ID 和已下载文件，只处理失败项。
