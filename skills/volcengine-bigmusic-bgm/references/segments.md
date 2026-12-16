# 按段落安排纯音乐

当用户给出前奏、主题、高潮或尾奏的长度时，用 `--segments`。只给出总长度时，直接用 `--duration`。每个段落写成小写段名、英文冒号和整数秒数，用逗号按播放顺序连接。整个段落表只传一次。

| 段名 | 适合的编排动作 |
|---|---|
| `intro` | 前奏，呈示主题动机或淡入 |
| `verse` | 主段，建立节奏，给解说留空间 |
| `chorus` | 副歌或高潮，增加旋律和织体密度 |
| `inst` | 器乐间奏，承接转场或演示段 |
| `bridge` | 桥段，改变和声或节奏以引向下一段 |
| `outro` | 尾奏，回收主题并结束 |

## 从剪辑点换算段长

例如 60 秒影片在第 10 秒进入演示、第 45 秒进入片尾。传入各段的持续秒数 `10,35,15`，不要写成累计结束时间 `10,45,60`。

```bash
uv run scripts/generate_bgm.py \
  '极简科技配乐，四四拍，96 BPM。前奏木琴呈示三音动机，间奏轻鼓与圆润低音进入，尾奏撤去鼓组，最后五秒自然淡出。' \
  --segments intro:10,inst:35,outro:15 --out demo.wav
```

同名段落可重复。下面的 90 秒结构先后两次回到主段，文案负责说明每次配器变化。

```bash
uv run scripts/generate_bgm.py \
  '人文纪录片，钢琴开场。第一段木吉他轻拨，桥段收紧节奏，第二段加入大提琴，高潮弦乐展开，结尾只留钢琴。' \
  --segments intro:10,verse:20,bridge:10,verse:20,chorus:20,outro:10 --dry-run
```

## 请求示例

首个示例的分段和总长会写入同一次 `GenBGMForTime` 请求。其余字段为 `Text`、`Version` 和 `EnableInputRewrite`。

```json
{
  "Duration": 60,
  "Segments": [
    {"Name": "intro", "Duration": 10},
    {"Name": "inst", "Duration": 35},
    {"Name": "outro", "Duration": 15}
  ]
}
```

- [官方 v5.0 约束](https://docs.volcengine.com/docs/audio-video-understanding-and-processing/generate-pure-music-1?lang=zh)规定多段时单段 5–120 秒、单段模式 30–120 秒、总长 30–120 秒。段落总长优先于文案，其次才是外层 `Duration`。
- 脚本拒绝显式 `--duration` 与分段总长不一致的输入，避免忽略用户指定的目标。文案里的自然语言时长由服务解释。
- 若时间轴包含短于 5 秒的动作，例如末尾 3 秒渐弱，把它写入上一段配器说明，保持原总长。要求精确到帧时，在成品上核对并剪辑。
- 针对固定切点，先检查文件实际时长，再试听切点前后各两秒。段落名无法保证某件乐器准确进出或严格锁定 BPM。
