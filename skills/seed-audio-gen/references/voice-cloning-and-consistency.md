# 角色音色与跨集一致性

## 选择参考

| 场景 | 做法 |
|---|---|
| 临时角色 | 用年龄感、音区、咬字和口音描述。选中满意版本后保存干声 |
| 平台预置音色 | 从[音色速查](speakers.md)或 `--list-speakers` 取候选，传 `--voice speaker://zh_female_vv_uranus_bigtts`。本地是历史快照，可用性以方舟为准 |
| 已授权的角色样音 | `--voice cast/lead.wav` 或公网 HTTP(S) 地址。不需要预注册 |
| 跨项目复用 | 使用方舟 Files API 注册过的 `--voice file://file-v-…`。这是平台 ID，本地文件直接写路径 |

参考音频、预置音色和已注册音色共用六个位置。不要把已混入其他人、音乐和音效的成品当作单人身份参考。只有混音时，先按台词分轨，听过独立人声再决定是否采用。

## 制作母版

固定一个角色的音区、共鸣、质地、口音和惯常节奏。把“压低音量”“笑着喘息”“一句后半段加快”等临场表演写在台词旁。主角之间至少安排两种容易听出的差异。使用普通音量、完整音节、无明显混响的单人样音，优先选择 10–25 秒的干净片段。平台允许每段 WAV/MP3 2–30 秒、≤15 MB。

```text
安静录音室里的单人干声。约四十岁的男性，中低音，胸腔共鸣，声线略有颗粒感，普通话自然。
他平静地说：“每天早上，我会沿河走到桥那边。今天水面结了薄冰，我就停下来听了一会儿。”
略微放轻声音提醒：“脚下慢一点。”再恢复正常音量：“我们会准时到的。”
```

对比候选时检查齿音、尾音、呼吸与底噪，别靠拉长静音凑时长。母版保存原始文件、授权范围、对应角色、参考顺序及试听片段。跨集始终回到同一份母版，避免接力克隆造成漂移。

## 复用与注册

```bash
uv run scripts/seed-audio-gen.py '@音频1 轻声问：“到了吗？” @音频2 笑着说：“你看窗外。”车轮逐渐减速。' \
  --voice cast/lead.wav --voice speaker://zh_female_vv_uranus_bigtts --include subtitles.srt
```

固定顺序写进角色表。不同集若只带出场人物，重新核对编号。超过六个固定角色时按场景选角，或分组录制再混音。低语、哭腔、喊叫和重叠对话最容易掩盖身份线索。先在短句中试听，再在音乐和环境声下复核。换情绪时优先调整表演，别同时更换参考和台词。

只有用户希望把授权素材托管到方舟时才执行注册。按[官方自有音色示例](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#speaker-preset)，下例依赖 shell 中已有的 `ARK_API_KEY`，会创建远端文件，`expire_at=-1` 表示长期保存。

```bash
curl --fail-with-body -sS https://ark.cn-beijing.volces.com/api/v3/files \
  -H "Authorization: Bearer $ARK_API_KEY" \
  -F purpose=voice -F model=doubao-seed-audio-1-5-261128 \
  -F file=@cast/lead.wav -F 'description=角色母版' -F expire_at=-1
```

确认返回 `status=active`，把 `id` 拼到 `file://` 后作为普通 `--voice` 使用。删除或到期后 ID 失效。注册使用方舟默认托管空间。不要把带私有 ID、密钥或签名链接的批次文件提交到公共仓库。
