# 方舟 Seed Audio 1.5 接口与运行手册

核对日期 2026-12-16。[音频生成 API](https://ark.volcengine.com/region:cn-beijing/docs/generate-audio-api) · [教程](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5) · [迁移说明](https://ark.volcengine.com/region:cn-beijing/docs/migrate-from-seed-audio-1-0) · [计费](https://ark.volcengine.com/region:cn-beijing/docs/model-pricing#audio-generation-pricing) · [错误码](https://ark.volcengine.com/region:cn-beijing/docs/error-codes)

## 请求

同步 `POST https://ark.cn-beijing.volces.com/api/v3/contents/generations`，`Authorization: Bearer $ARK_API_KEY`。先[开通服务](https://ark.volcengine.com/region:cn-beijing/openManagement)，再取[方舟密钥](https://ark.volcengine.com/region:cn-beijing/apikey)。无需轮询。`--dry-run` 可查看本地构造的请求。

```json
{
  "model": "doubao-seed-audio-1-5-261128",
  "content": [
    {"type":"text","text":"@音频1 轻声说：“车来了。”随后是车门开启的气流声。"},
    {"type":"audio_url","role":"reference_audio","audio_url":{"url":"speaker://zh_female_vv_uranus_bigtts"}}
  ],
  "output_format":"wav",
  "audio_config":{"sample_rate":48000},
  "include":["subtitles.srt"],
  "watermark":false
}
```

每个媒体对象的 `type` 同时是地址对象的键，地址放在内层 `url`。只有文本没有 `role`。图片和音频本地文件会转换为 Data URL，整个 JSON 限 128 MB。远程素材的可达性、格式、时长和字幕内容由服务端校验。

| CLI | role | 输入约束 |
|---|---|---|
| `--voice` | `reference_audio` | WAV/MP3 本地或 HTTP(S)，2–30 秒，≤15 MB。和预置、自有音色合计最多 6 个，音频总长 ≤180 秒 |
| `--image` | `reference_image` | 一张本地或 HTTP(S) 图片，≤10 MB。JPEG/PNG/WebP/BMP/TIFF/GIF/HEIC/HEIF |
| `--video` | `reference_video` | 一个 HTTP(S) 或 TOS 视频，可同时传声音 |
| `--separate` | `separate_audio` | 一个本地或 HTTP(S) WAV/MP3，2–360 秒，≤90 MB。不能用音色 ID |
| `--dub` | `dubbing_video` | 一个 HTTP(S) 或 TOS 视频，建议有清晰中英文原声 |

图片和视频宽、高各 300–6000 px，宽高比 0.4–2.5。MP4/MOV 视频长 4–360 秒，12–60 fps，360p/480p/720p/1080p，总像素 172800–2086876。公网视频 ≤200 MB，TOS ≤1 GB。TOS 需要[同账号同项目的桶授权](https://ark.volcengine.com/region:cn-beijing/docs/file-api#tos-authorization)。确认地址有效期覆盖排队和生成。

## 参数

| 选项 | 含义 |
|---|---|
| `--format` | `wav` 默认制作母版，`mp3` 兼容试听，`ogg_opus` 小体积分发，`pcm` 供已知裸流规格的下游程序 |
| `--sample-rate` | WAV、MP3、PCM 可选 8000 / 16000 / 24000 / 32000 / 44100（默认）/ 48000。Ogg Opus 仅 48000 |
| `--speech-rate` / `--loudness-rate` | 整数 −50 到 100，默认 0。仅文生和参考生成 |
| `--pitch-rate` | 整数 −12 到 12，默认 0。仅文生和参考生成 |
| `--watermark` | 在末尾加节奏标识。隐式标识由平台处理 |
| `--include video_url` | 参考视频、翻配可额外返回同格式成片。字幕单独交付 |
| `--include subtitles.srt` / `--include subtitles.jsonl` | 生成和自动翻配的字幕。每种重复传一次选项 |
| `--include subtitles_source.srt` / `--include subtitles_source.jsonl` | 仅自动翻配，返回原片字幕 |

SRT 为句级。实测生成的 JSONL 行有 `char/start/end`，自动翻配有 `text/start/end`，时间单位为秒。先看实际字段再做对齐。外部 SRT 模式下服务端会忽略所有字幕输出，CLI 提前拒绝这一组合。

### 语言

创作时在提示词指定语言，覆盖 21 种。视频翻配用 `--target-language` 选一个目标，另有 9 个代码。西班牙语和葡萄牙语按目标地区选码。

| 范围 | 语言代码 |
|---|---|
| 生成和翻配 | 中文 zh、英语 en、日语 ja、韩语 ko、德语 de、法语 fr、泰语 th、印尼语 id、越南语 vi、马来语 ms、菲律宾语 fil、意大利语 it、俄语 ru、荷兰语 nl、波兰语 pl、土耳其语 tr、阿拉伯语 ar、西班牙 es-ES、墨西哥 es-MX、巴西 pt-BR、葡萄牙 pt-PT |
| 仅翻配目标 | 瑞典语 sv、芬兰语 fi、丹麦语 da、挪威语 no、捷克语 cs、匈牙利语 hu、希腊语 el、罗马尼亚语 ro、印地语 hi |

- `--term '源词=目标译法'` 指定术语，`--term '热词'` 加强识别。共 ≤20 项，每端不超过 50 字符、5 个词。映射到 `dubbing_config.glossaries`。
- `--custom-subtitle` 接受 HTTP(S) 或 TOS 上的目标语 SRT。用 UTF-8，序号和时间顺序正确，分句大于 0 且 ≤15 秒，不重叠，不越过视频结尾。先试读长句，模型不自动压缩。与术语、热词互斥。
- `--dialogue-enhancement` 可选 `off`（默认）、`low`（略降背景）、`medium`（说话时压低，停顿时恢复）、`high`（嘈杂现场）。不会移除全部背景。

## 批量与重试

`uv run scripts/seed-audio-gen.py --batch @jobs.json --concurrency 3 -o renders`。也可直接传 JSON 数组。相对路径基于运行目录。每项独立，长选项去掉前导短横并把中间短横换为下划线，`voice`、`include`、`term` 用数组。正文用 `prompt`，`--prompt-file` 只用于单条命令。

```json
[
  {"prompt":"@音频1 说：“听见潮水了吗？”随后有远处的海浪。","voice":["cast/lead.wav"],"include":["subtitles.jsonl"]},
  {"prompt":"输出两轨。第一轨合并对白和所有音效，第二轨仅背景音乐。","separate":"mix.wav"},
  {"dub":"tos://bucket/film.mp4","target_language":"es-MX","term":["月港=Puerto Luna"],"include":["subtitles.srt","video_url"]},
  {"dub":"tos://bucket/film.mp4","target_language":"pt-BR","custom_subtitle":"tos://bucket/br.srt","include":["video_url"]}
]
```

- 同一主账号共享 120 RPM、5 并发。单进程默认 3，可设 1–5。所有 POST 含重试间隔至少 0.51 秒。多个进程不共享计数，优先合并为一个批次。
- 并发或速率 429 最多重试 20 次。随机指数退避从 2–4 秒逐步增至 30–60 秒，遵守 `Retry-After`，单次要求超过 900 秒则停止。明确的额度耗尽、用量封顶、认证失败和参数错误直接报告。
- 建连失败、HTTP 408/500/502/503/504 最多额外尝试 3 次。读超时为 1800 秒。发出后失联且结果未知时停止，先核对方舟用量以避免重复生成。重试明细记在 `retries`，进度写 stderr。
- 音频、视频和字幕的临时地址有效 24 小时，每个最多下载 100 次。脚本立即流式下载，每个文件遇临时错误独立重试 3 次，成功后才改名。某一文件失败仍保留其他产物。常规结果不含签名地址。
- 中断或下载重试耗尽时，用 `uv run scripts/seed-audio-gen.py --resume-downloads <任务子目录>` 补取待下载文件。仅对本机可信任务使用。无需 Key，不会再次提交生成。任务目录里的 `.pending.json` 含临时签名地址，不要分享或提交。全部下载成功后脚本会删除它。服务端没有返回的产物无法补下载。
- stdout 是 JSON。批处理的 `results` 按输入顺序排列，任一失败时退出码非零。`result.meta.json` 记录请求标识、服务端用量、文件和错误等。按 `files[].path` 取用本地产物。
- 估算金额按 `usage.duration_ms / 60000` 乘输出单价。每分钟普通生成及无视频参考 1 元，视频参考 6 元，翻配 4 元，分轨 0.35 元。分轨返回的用量已合计，不再乘轨数，复合轨算一轨。`final_duration_ms` 是后处理时长，分轨时可能也是累计值。实际账单以控制台为准。

## 回归检查

[SeedRouter 的四类任务测试](https://seedrouter.ai/zh/blog/seed-audio-1-5-api) → **做回归样片**。固定一段近场独白、一段可见接触动作和一段带专名的中英文视频。逐项核对声轨时长、峰值、空轨、翻译与字幕。第三方网关的模型名和任务轮询方式不要代入本脚本。
