# P3 周月年证据归纳与质量监控实施计划

**目标**：让周、月、年专题的每条判断可回溯到每日事件，并用同一口径记录采集、转录及发布质量。

**实现范围**：复用 `data/YYYY-MM-DD.json`、`data/reserve/YYYY-MM-DD.json`、`data/periods/` 和 `data/stats/`。专题继续使用现有 `reviewed` 数据格式，新增字段用于证据追踪与修订。检查以 Python 标准库及现有 GitHub Actions 为主。

## 1. 建立可回溯的专题证据

- [ ] 在 `pipeline/period_evidence.py` 中读取公开及储备档案，以 `event_id` 建索引，保留同一事件的原始时间与更新记录。对同一 ID 的公开与储备版本去重，保留对应档案路径。
- [ ] 对 `data/periods/{7,30,365}.json` 的专题条目增加 `supporting_event_ids`、`counter_event_ids`、`revision_history`。每轮从期间内事件提炼候选结论，可引用有日期且标为背景的窗口外事件。宏观报告作为对照证据，关联类型沿用现有事件关系标准。
- [ ] 在 `tests/test_period_evidence.py` 覆盖未知 ID、跨期背景、同事件跨层重复、反例触发修订。使用 `python -B -m unittest discover -s tests -p test_period_evidence.py -v` 验证。首批仅更新能够逐条核对原始链接和事件 ID 的专题。

## 2. 固定质量统计口径

- [ ] 在 `pipeline/quality_report.py` 输出与 `data/stats/YYYY-MM-DD.json` 兼容的统计。第一版计算独立事件数、公开及储备数、五洲覆盖、重复 ID、缺失来源、来源类型覆盖。统计必须注明时间窗口、数据截至时间与未分类数量。
- [ ] 音频统计分别记录发现、下载、机器转录及已审核数量，并附 24 小时和 72 小时窗口。完整节目列表未经验证时，将覆盖率记为未知并保留已观察数量。以 `tests/test_quality_report.py` 覆盖缺失分母、跨层重复、失败重试和待审核状态。
- [ ] 将 `python -B -m unittest discover -s tests` 与质量报告生成接入 `.github/workflows/collector-pilot.yml`。以 2026-12-05 的现有统计与归档作回归样本。保留原始统计口径与新口径之差，避免将回补事件计作当日新增。

## 3. 补齐运行验收证据

- [ ] 在具备转录依赖的受控环境，对一个已记录公开节目实跑发现、完整下载和 `pipeline/audio_transcribe.py`。验收记录包括 episode ID、日期、字节数、分段数、处理状态和错误阶段。原始音频、转录正文和凭据留在受控环境。
- [ ] 以合并 SHA 核对 Pages 部署结论，从公开站点检查首页、`data/index.json` 和最新日报，浏览器确认新闻卡片正常渲染。将工作流链接与线上检查结果分别记录。
