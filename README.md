# 环球时事日报

静态网站。Settings → Pages → Deploy from a branch → main → /(root)。

每日数据保存为 data/YYYY-MM-DD.json，格式为 {"items":[{"region":"亚洲","category":"政治","time":"事件时间","title":"标题","facts":"核心事实","background":"背景","impact":"影响","uncertainty":"核验限制","sources":[{"name":"原始来源","url":"https://example.com"}]}]}。更新 data/index.json 为日期字符串数组（最新在前）。仅发布已核验内容。日归档已有核验条目；自动发布尚未接通，音频候选需先经独立来源核验。

## 播客音频转录

`data/audio/YYYY-MM-DD.json` 记录节目发现情况、发布时间、音频链接和审核状态。小宇宙节目页的 `og:audio` 是可下载的原音频；节目 Show Notes 不是转录。

在有网络的机器运行（首次下载 Whisper 模型；CPU 可运行，GPU 可按环境调整）：

```bash
python -m venv .venv
.venv/bin/pip install 'faster-whisper==1.2.1' 'av==15.0.0' socksio
.venv/bin/python pipeline/audio_transcribe.py 'https://www.xiaoyuzhoufm.com/episode/EPISODE_ID' --output data/audio/transcripts/EPISODE_ID.json
```

输出带时间戳的机器转录，状态为 `machine_transcript_unreviewed`。人工复听疑难人名、数字、日期；逐条核对原始来源，再把有价值的事件写入日报。脚本会在输出旁下载 `.m4a`，该音频文件不应提交到仓库。
