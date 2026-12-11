# AI技术深度资讯编辑与生成

公开内容源：`data/ai/reports.json`。按唯一GUID索引，不按来源URL替换：多个知识条目可引用同一篇论文。已有GUID、link、pubDate及订阅地址保持不变；修订日期单独放在正文。

正文至少解释：原方法瓶颈、具体机制、关键证据、替代解释、成本与采用价值。每条列机构、发表平台/状态或官方发布载体，来源附章节/表格定位。没有全文技术细节时说明证据边界，不凭新闻稿补写算法。不单列复现状态。

研究筛选以近3–6个月高价值原始成果为主，优先大型实验室、企业研究院与顶尖高校；实质修订入选须列初稿日期。机构规模不是质量证据，无热度统计不宣称热门。

公开内容与私有研究计划分开。公开源不得引入个人研究数据、身份条件化方案或医疗训练项目细节。

离线生成：

```sh
python pipeline/ai_feed.py
python pipeline/ai_feed.py --check
python -m unittest discover -s tests -p test_ai_feed.py
```

仅生成`ai-feed.xml`，不改全球新闻或主题RSS。HTML使用基础标题、段落、列表、表格与自适应宽度公式图，数学使用版本化PNG公式图、中文变量释义与可独立阅读的纯文字备用说明，XML统一转义；description与content:encoded提供同一完整内容。保留既有发布日期可降低重推风险，但不同阅读器对正文更新的行为仍由客户端决定。

公式以独立 `:::formula id` 段落引用同一记录中的公式定义。数学LaTeX仅用于离线制图，不直接交给RSS阅读器渲染。图片使用内容版本化路径；图片关闭时仍有中文alt与可见文字版。重新制图可运行 `python pipeline/render_ai_math.py`（需要matplotlib）；CI生成Feed不需要该依赖。

## 生成与新闻发布隔离

AI内容新增或修订必须以公开源 `data/ai/reports.json` 为入口，生成 `ai-feed.xml`，在同一提交保存两者；提交前运行 `python -B pipeline/ai_feed.py --check` 和 `python -B pipeline/run_checks.py ai`。不得只追加XML或删除已有GUID来消除差异。已公开并发内容的对账保留 `published_extensions` 中原始XML、哈希和准确公开提交出处；不代表新一轮事实核验。

`AI feed integrity` 独立工作流在AI相关文件变更时严格检查源与生成结果、正文安全和稳定订阅标识；失败保持红色并附作业说明，不自动批准或修改内容。国际新闻入库、并发发布重试、Pages和采集试运行仅执行 `python -B pipeline/run_checks.py news`，不会导入 `test_ai_*.py`；任何新闻测试失败仍阻止对应发布。完整本地回归使用 `python -B pipeline/run_checks.py all`。新增AI专属测试统一命名 `test_ai_*.py`。

AI订阅当前使用GitHub原始文件地址，Pages负责国际新闻网站及最新/周/月/年四个RSS。独立AI检查不承诺阻止直接提交后原始文件立即可见，也不掩盖AI校验失败；需要在提交前按上述步骤核对。原每小时新闻监测及现有定时调度不变。
