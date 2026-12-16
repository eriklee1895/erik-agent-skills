# 视频翻译与审校配音

中英文原片可以直接翻配。已有目标语字幕时直接从第二步开始。若需改写剧情、指定新演员或为静音视频配音，使用[视频参考](video-foley.md)。

## 自动翻译与双语审校

按[语言代码表](ark-api.md#语言)选择目标市场。把术语和热词交给自动翻译，保留源语言和目标语言两份字幕。

```bash
uv run scripts/seed-audio-gen.py --dub "$VIDEO_URL" --target-language es-MX \
  --term '月港=Puerto Luna' --term 'Mira' --dialogue-enhancement medium \
  --include video_url --include subtitles.srt --include subtitles_source.srt
```

逐条对照专名、数字、单位、否定词和说话人。源字幕听错专名时补热词，译法需要统一时用术语。对品牌台词、笑点和口语断句有明确要求时，直接编辑目标字幕。

## 用审定的目标语 SRT 配音

先试读每个时间窗。台词太长时精简译文或重新分句。检查 UTF-8 编码、序号、是否重叠和越界，每句最长 15 秒。将审定稿放到获授权地址，保持目标语言和字幕一致。

```bash
uv run scripts/seed-audio-gen.py --dub "$VIDEO_URL" --target-language es-MX \
  --custom-subtitle "$APPROVED_SRT_URL" --include video_url
```

此模式直接使用审定稿，不传术语或字幕输出选项。源字幕和审定稿另外保留。检查每句尾部、叠话和笑声，确认环境与音乐在停顿处没有突然变响。翻配只改音轨，画面口型保持原样。

## 批量制作不同语言

每个目标语用一条独立任务，所有版本共用源片。见[批量 JSON](ark-api.md#批量与重试)。选择一个包含专名和明显情绪变化的片段先听，再批量提交。
