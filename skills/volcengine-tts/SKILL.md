---
name: volcengine-tts
description: >
  Generate speech from text with Volcengine Doubao SeedTTS 3.0 (火山引擎豆包语音合成大模型 3.0).
  Use for text-to-speech, TTS, 配音, 旁白, 朗读, 口播, audio narration, multilingual or dialect
  voiceovers, expressive audio tags, pronunciation control, voice selection, batch synthesis
  and word timestamps. For an existing script or transcript. Excludes ASR, music, source-video
  translation, training voices and live bidirectional conversations.
---

# 豆包语音合成 3.0

使用 `uv run` 执行本 skill 的 `scripts/volcengine-tts.py`。示例路径相对本目录。在项目中使用脚本绝对路径，保留用户的工作目录，或用 `-o` 指定输出目录。依赖由 uv 自动安装。

调用固定使用 `doubao-seed-tts-3.0`。从环境变量、当前目录 `.env`、`~/.volcengine.env` 依次查找 `VOLC_SPEECH_API_KEY`。使用[语音控制台](https://console.volcengine.com/speech/new/setting/apikeys?projectName=default)中已开通语音合成大模型 3.0 的项目。不要打印密钥。查询本地表和 `--dry-run` 无需密钥。

## 先生成一段可用的配音

```bash
uv run scripts/volcengine-tts.py '第一场雪落下来的时候，整条街都安静了。你听，连脚步声都变轻了。' \
  --speaker Vivi --language zh --instruction '像给朋友讲晚安故事一样，轻声、温柔，句间稍作停顿。' \
  --speed 0.93 --bit-rate 160000 -o ./tts-output
```

1. 先确定要读的正文、输出语种和角色。将表演要求放入 `--instruction`，避免把舞台说明、URL、说话人名字一起念出。用户要求原文朗读时保留文字，不擅改数字、措辞或语种。
2. 已知语种就显式传 `--language`。它控制发音，翻译需另行完成。长稿按段落切分，每次最多 10,000 字符。多角色分条合成。
3. 长稿先试读包含专名、情绪转折或公式的短段，检查读音、停顿和字幕。对比音色用同一段话，调整语气时先固定音色和速度。按目标时长调速时，可用当前倍率乘以“实际时长 / 目标时长”估算下一次倍率，重新合成后复测。
4. 读取 JSON 的 `error`、`audio_file`、`duration_ms`、`words`。交付音频路径，需要剪辑时附同名 `.meta.json`。批量任务逐项检查，保留成功项，只重试失败项。

## 选音色和语种

默认 Vivi 3.0。可用名称、含版本的全名或完整 `voice_id`。先按用途选，必要时看[场景试听](references/volcengine-speakers.md)。不要把整份音色 JSON 载入对话。

| 用途 | 可试音色 | 建议 |
|---|---|---|
| 日常口播、科普 | Vivi、云舟 | 先用原速，再针对听感加一条指令 |
| 教学、客服 | Tina老师、暖阳女声 | 用词典处理专名，数字和单位先试读 |
| 故事、角色 | 温柔妈妈、悬疑解说、团子 | 在转折前加局部标签 |
| 英文 | Dacey、Tim | 美式用 `en`，英式可筛选 `accent=英式` 并用 `en-GB` |
| 方言 | 安逸川妹、粤语小滨 | 四川话用 `zh-CN-x-sichuan`，粤语用 `yue` |

```bash
uv run scripts/volcengine-tts.py --list-speakers --filter scene=教学场景 --filter gender=女
uv run scripts/volcengine-tts.py --list-speakers --filter native=英语 --filter accent=英式
uv run scripts/volcengine-tts.py --list-languages
uv run scripts/volcengine-tts.py 'The snow fell overnight.' -s Dacey --language en
uv run scripts/volcengine-tts.py '今天的天气巴适得很，走嘛，出去晒太阳。' -s 安逸川妹 \
  --language zh-CN-x-sichuan --instruction '用地道的四川话说，像在招呼邻居。' --dialect-boost
```

全部预置音色支持跨语种。筛选字段 `native` 表示发音人原始语种，`scene` 仅覆盖官方标注过场景的子集。多个条件同时匹配。查询 `name` 用全名，如 `name=Vivi 3.0`。已有的账号专属 3.0 音色用 `--custom-voice -s '<voice_id>'`，仅复刻音色可再用 `--similarity-boost`。

## 控制表达

**全段指令**用 `--instruction` 描述对象、语气和节奏，可重复。方言增强读取第一条指令。精确语速和音量用 `--speed`、`--volume`，均为 0.5 至 2 的倍率，默认 1。音高偏移 `--pitch` 为 -12 至 12 的整数。

**局部标签**用英文半角方括号。表达标签影响后续语句，情绪转折或跨长段时重新标注。人声事件放在实际发生的位置，避免同时写笑声标签和“哈哈哈”。只在用户需要表演效果时添加，不用标签描述环境音或画面。

```bash
uv run scripts/volcengine-tts.py --list-tags
uv run scripts/volcengine-tts.py '[happy]下雪啦！[chuckles]快来看！[surprised]咦，窗台上怎么有一串小脚印？' -s 团子 --language zh
uv run scripts/volcengine-tts.py --list-tags --no-fidelity-boost
uv run scripts/volcengine-tts.py '[curious]你知道吗？[thoughtful]其实每一片雪花，都经过了一段漫长的旅行。' \
  -s 云舟 --language zh --no-fidelity-boost
```

默认质量优先，支持 36 个标签。需要更多标签或缩短首包等待时用 `--no-fidelity-boost`，支持 82 个标签。两种模式的中文写法有差异，优先使用查询返回的英文键。含普通方括号、Markdown 链接或数组的正文用 `--no-inline-tag`，避免括号内容被过滤。SSML 自动关闭标签解析。

## 发音、停顿和字幕

```bash
uv run scripts/volcengine-tts.py '重庆的天亮了。' --language zh --tone '重庆/(chong2)(qing4)'
uv run scripts/volcengine-tts.py '今天讲 **勾股定理** $a^2+b^2=c^2$。' --language zh -s Tina老师 --markdown-filter
uv run scripts/volcengine-tts.py '<speak>我们先停一下。<break time="500ms"/>现在继续。</speak>' --language zh --ssml
```

- `--tone` 可重复。逐音节指定拼音，或用 `--tone 'omg/oh my god'` 转写。默认处理日期、数字。确需关闭时用 `--no-text-normalization`。
- 朗读 Markdown 或 LaTeX 用 `--markdown-filter`（别名 `--latex`）。用 shell 单引号保护美元符号。公式可能读对但只返回一个很短的对齐词。需要逐词高亮时，另备口语稿如“A 的平方加 B 的平方，等于 C 的平方”，画面仍显示原公式。
- `--silence-duration` 只在整段末尾追加 0 至 30000 毫秒静音。SSML 使用完整文档，先验证具体标签。
- 默认对支持的语种请求字词级字幕。明确指定不支持的语种时自动关闭，强制 `--subtitle` 会报错。默认 `auto` 会尝试开启字幕，若首段识别出的语种不支持，改用明确代码或 `--no-subtitle`。不要编造缺失的时间戳。

## 批量与输出

```bash
uv run scripts/volcengine-tts.py --language zh -c 3 --batch '[
  {"text":"听见风声了吗？","speaker":"团子","instructions":["压低声音，略带好奇"]},
  {"text":"[whispering]听见了。","speaker":"云舟","speed":0.95,"silence_duration":300}
]'
```

批量项用 `text` 和下划线参数名覆盖全局值。列表字段用 `instructions`、`tone`，布尔字段如 `subtitle`、`fidelity_boost`、`inline_tag`。独立片段默认并发 3，按输入顺序返回各自文件。连续段落可传同一个 `--session-id`（建议每篇新建 UUID），任何一项有会话 ID 时整批串行。不要在独立稿件或对比试听之间复用会话。

默认输出到 `./tts-output/`，MP3、24000 Hz、64000 bps。可选 `--format pcm` 或 `--format ogg_opus`。用 `--dry-run` 预览实际 URL 和请求体，`--help` 查看参数。详见[接口、格式约束、错误处理与旧命令迁移](references/volcengine-api-docs.md)。

维护时运行 `uv run scripts/refresh-speakers.py` 从官方公开文档更新音色、语种、标签和试听索引。仅重建试听索引用 `--from-json`。
