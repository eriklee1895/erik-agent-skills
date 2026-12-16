# Doubao SeedTTS 3.0 接入与迁移

2026-12-16 按火山引擎[接入概述](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-intro)和[单向流式 HTTP](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming)核对。本 skill 为已有文字生成文件，整段提交，流式收音。实时增量文本、打断和分批提交使用另一套[双向 WebSocket 协议](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-websocket)，不在本 CLI 范围内。

## 迁移已有调用

3.0 与历史版本不兼容。脚本固定模型，不降级。批量中未知字段会报错，避免旧参数被忽略。

| 旧用法 | 当前用法 |
|---|---|
| `--model`、旧 Resource ID、`req_params` 和字符串化的 `additions` | 直接发送 JSON，顶层 `model_id=doubao-seed-tts-3.0` |
| 旧版 `speaker` ID | 用 `--list-speakers` 重选。支持 `-s Vivi` 或 `--voice-id multi_female_vv_v3_uranus_bigtts`，URL 编码为单一路径段 |
| `--speech-rate 20`、`--volume -10` | `--speed 1.2 --volume 0.9`，倍率等于 1 加旧值除以 100。旧值 0 对应 1 |
| `--context`、批量 `context_texts` | 重复 `--instruction`，批量用 `instructions` 数组，写入 `voice_settings.instructions` |
| `--language zh-cn` 或单独指定方言 | `--language zh` 或完整方言码。注意 `es-MX`、`pt-BR` 等大小写 |
| `--latex-parser v2`、`--strip-markdown` | `--markdown-filter`，批量用 `markdown_filter: true`。需要移除 emoji 时先清理朗读稿 |
| WAV | 原生选 MP3、PCM 或 Ogg Opus。需要 WAV 时可将实际采样率代入 `ffmpeg -f s16le -ar 24000 -ac 1 -i clip.pcm clip.wav` |
| 音色热度、旧语种筛选 | 公开预置表无热度排名。按 `native`、`accent`、`scene`、`gender`、`name`、`voice_id` 精确筛选 |
| 旧版数字错误码和 `data` 分片 | 按 `event` 解析 JSONL，用 `error.code` 诊断 |

## 请求字段

`POST https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming`

请求头为 `Content-Type: application/json`、`X-Api-Key` 和每次请求独立的 `X-Request-Id`。下例展示关键字段，可用 `--dry-run` 查看完整请求。不要将密钥写入命令、日志或元数据。

```json
{
  "model_id": "doubao-seed-tts-3.0",
  "text": "[happy]重庆，早上好！",
  "language_code": "zh",
  "output_format": {"format": "mp3", "sample_rate": 24000, "bit_rate": 160000},
  "voice_settings": {
    "speed": 1.0, "volume": 1.0, "pitch": 0,
    "instructions": ["像早间电台主持人一样明快自然"],
    "fidelity_boost": true
  },
  "enable_subtitle": true,
  "enable_inline_tag": true,
  "pronunciation_dictionary": {"tone": ["重庆/(chong2)(qing4)"]}
}
```

- `text` 和 `ssml` 二选一。脚本的 `--ssml` 将正文放入后者。实测 `<break time="500ms"/>` 可用于句间停顿，其他标签需单独验证。
- `voice_settings` 还可包含 `dialect_boost` 和复刻专用的 `similarity_boost`。仅使用账号已获授权的音色。训练和设计分别见[音色注册](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-voice-cloning-register)和[音色设计](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-voice-design-api)。
- 顶层可传 `session_id`、`text_normalization`、`enable_markdown_filter`、`silence_duration`。`--watermark` 设置 `watermark.aigc_watermark=true`，在末尾添加节奏标识。CLI 未暴露隐式元数据水印。
- MP3 和单声道裸 PCM 的 `--sample-rate` 可取 8000、16000、22050、24000、32000、44100、48000 Hz。Ogg Opus 固定 48000 Hz。压缩格式支持 `--bit-rate 64000` 或 `160000`，8000 Hz 的 MP3 只支持 64000。PCM 省略码率。
- [标签最佳实践](https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices)区分后续表达和当场插入的人声。两种质量模式的中英文标签对见 `tags.json`。例如 `[crying]` 在质量优先表对应“哭着说”，在扩展表对应“边哭边说”。文档外的方括号内容可能被服务端移除，脚本会提前报错。

## 接收与核验

1. 收到 `ready` 后记录 `session_id`。按换行拆事件，每个 `audio` 字段分别解码 Base64，顺序写入临时文件。多次 `alignment` 的字词时间已经相对整条音频，直接按返回顺序合并。
2. 仅接受 `final`、`is_final=true`、`reason=TTS_STREAM_FINAL_REASON_CLOSED` 且有音频的结果。缺失结束事件、无效音频和错误事件不会留下半成品。HTTP 429、5xx、限流或内部错误、连接中断最多尝试 3 次，间隔 1 秒和 2 秒。
3. stdout 单条结果与同名 `.meta.json` 一致。音频时长为 `duration_ms`，字词时间为秒，`confidence` 可缺省。`text` 保留输入，`sentence_text` 合并对齐文本，可能已移除标签或转写。`text_words` 是 `words` 长度，服务端字符统计另见 `usage.characters`。关闭字幕后 `words` 为空，无法从它推算时长。
4. 批量返回 `results`、`total_duration_ms`、`success_count`、`fail_count`。有失败项时退出码为 1，仍可从 stdout 解析已成功的文件。参数错误检查 stderr。不要将 `--dry-run` 的请求预览当成已生成音频。

[官方错误码](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-errors)可按 `error_code` 查询。400 检查 `param`、语种、字幕和音频格式。401 核对语音 API Key。402 检查额度。403 若出现 `volc.seedtts3.default`，确认 Key 所属项目已开通 3.0，若为 `voice_access_denied` 则检查指定音色权限。404 重新确认 ID。429 降低并发。排查时保留 `log_id`、`request_id`。

## 数据来源与复测

- [完整预置表](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-voice-list)提供名称、ID、性别、原始语种及口音。[场景和试听表](https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1)按 ID 去重并合并多场景。当前 543 个预置音色，69 个带官方试听。未标注场景的音色仍可合成。
- [语种表](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support)中使用合成代码列，119 个语言或方言代码中 43 个支持时间戳。复刻录音语种编号不能用作合成代码。
- `uv run scripts/refresh-speakers.py` 读取以上文档及标签页的官方 Markdown 导出。若数量明显减少或表结构改变，先检查源文档。无需 AK/SK。
- 在 skill 目录运行 `uv run --python 3.12 --with pytest --with requests --with mutagen --with python-dotenv --with pydantic pytest -q scripts`。在线验收时使用非敏感短稿，检查时长、字词时间和实际试听结果。
