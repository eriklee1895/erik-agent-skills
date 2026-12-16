---
name: volcengine-bigmusic-bgm
description: >
  使用火山引擎 BigMusic v5.0 生成 30–120 秒的独立无人声背景音乐。适用于明确指定 BigMusic、
  需要按总时长生成视频或文章配乐、或需要用 Segments 指定前奏、主歌、副歌、间奏、桥段和尾奏的任务。
  Generate instrumental BGM with an explicit target duration or an ordered musical structure.
---

# BigMusic v5.0 纯音乐

交付独立 WAV 或 MP3。只要配乐方案时给出中文描述和段落安排，无需提交生成。旁白、成片混音和精确帧对齐留到剪辑环节。

## 场景速查

用本技能的 [`scripts/generate_bgm.py`](scripts/generate_bgm.py)。在技能目录设 `BGM=scripts/generate_bgm.py`，从其他目录运行时改为脚本绝对路径。

| 需求 | 先读 | CLI 示例 |
|---|---|---|
| 已知成片时长，生成独立配乐 | [时长与风格](#时长与风格) | `uv run "$BGM" '人文短片，木吉他分解和弦，钢琴低声回应，留出旁白空间' --duration 90 --out film.wav` |
| 明确前奏、间奏、尾奏长度 | [分段编排](references/segments.md) | `uv run "$BGM" '科技解说，合成器铺底，间奏加轻鼓，尾奏回归木琴' --segments intro:10,inst:35,outro:15 --out tech.wav` |
| 检查分段与总长，不调用模型 | [请求示例](references/segments.md#请求示例) | `uv run "$BGM" '弦乐渐强，钢琴收尾' --segments verse:20,chorus:15,outro:10 --dry-run` |
| 输出小体积试听版 | [输出与验收](#输出与验收) | `uv run "$BGM" '竹笛与古筝对答，五声音阶，节奏舒缓' --duration 45 --format mp3 --out demo.mp3` |

## 时长与风格

- 用中文说明用途、曲风、主奏乐器、节拍与动态变化。纯器乐的 `verse`、`chorus` 也可以表达主段和高潮，不需要歌词。
- 只有总时长时用 `--duration`，整数 30–120 秒，默认 60。已有段落表时用 `--segments`，脚本自动计算总长。两个选项同时传入时必须一致。
- 多段时每段至少 5 秒。单段或全部段落之和仍须在 30–120 秒内。超出范围时明确说明限制，先规划剪辑或分曲方案。不要擅自改变目标时长。
- 服务按段落总长、文案指定时长、外层 `Duration` 的顺序确定目标长度。避免在文案中重复指定冲突的总时长。段名决定结构意图，实际节拍和进出点仍需复核。

| 用途 | 可用的声音描述 |
|---|---|
| 课程与讲解 | 轻钢琴短句，规律的低音脉冲，降低中频旋律密度 |
| 科技演示 | 柔和合成器、短促木琴和轻鼓，高潮保留开头的三音动机 |
| 人物故事 | 木吉他分解和弦，大提琴在段落转折时进入，结尾回到独奏 |
| 产品发布 | 明快鼓组带动上行弦乐，尾奏给品牌展示留白 |
| 冥想与专注 | 长音铺底，音色缓慢变化，无突发重音与强打击乐 |
| 文化与旅行 | 竹笛与古筝轮流演奏，留出气口，用短尾音收束 |

## 调用

需要 `uv`。实际生成使用 `VOLC_ACCESSKEY`、`VOLC_SECRETKEY`，依次从进程环境、当前目录 `.env` 和 `~/.volcengine.env` 读取。`--dry-run` 不需要凭据。不要输出密钥。

固定使用按时长计费的 `GenBGMForTime`，需开通相应服务。提交后由脚本轮询 `QuerySong` 并下载音频。无需自建 TOS 桶。`--timeout` 指定轮询超时秒数，默认 300。详见[接口、鉴权和错误码](references/api-links.md)。

## 输出与验收

- `--out` 默认 `./bgm.wav`。`--format wav` 保留原始 WAV，`--format mp3` 需要本机 FFmpeg 转码。以 stdout JSON 的 `audio_file` 为准。`--meta` 另写元数据，含签名下载地址，不要公开或提交。
- 检查 `error`、`log_id` 和 `request_body`。`duration` 是请求的秒数。用 `ffprobe -v error -show_entries format=duration -of csv=p=0 film.wav` 量实长，并试听开头、段落交界和结尾。需要贴合固定片长时在后期处理余量。
- `200028` 时核对是否开通按时长计费。`50000001` 表示音乐相似度校验未通过，改用具体原创乐器组合和节奏描述，可选 `--rewrite` 让服务扩写。保留用户指定的分段和总长。超时先核对已有任务状态，避免重复提交。
