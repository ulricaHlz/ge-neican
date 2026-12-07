# 来源补充与线索交接

2026-12-07从“国际时事资讯工作流：21国扩大版与来源对照”（聊天01a237f4-9a51-7100-b306-b4d28c8b8469）提取来源入口。仅借鉴来源，不移植日报栏目、来源配额、题材比例或观察点栏目。现有网页与Feed整理方式、每4小时流程、原每小时监测任务保持原配置。

## 登记与实测

来源库从54项扩充为66项。新增IAEA、SEC、BLS、南非总统府、南非议会、PINA/PACNEWS、ANTARA、LB.ua、Nairametrics、澳大利亚统计局、世界银行及NASA。既有中国外交部、日本外务省等入口不重复新增。

每个新增来源保存discovery_provenance（借鉴出处）及last_discovery_check（本次真实采集结果）。active仅表示本次索引提取到候选链接，不表示文章已读、内容新鲜或新闻获批；pending_validation保留失败原因。此次6项索引采集成功，共127个候选URL；6项待验证。完整初次和修正后结果见[source-validation/20261207-workflow-sources.json](source-validation/20261207-workflow-sources.json)。南非总统府保留为人工补核入口，ANTARA本机证书失败不通过关闭TLS校验绕过。

PINA按聚合渠道登记，逐篇追踪PACNEWS、成员媒体或其他原始出处；LB.ua转载通讯社时同样保留原始来源，同一稿件的不同域名不算独立证据。机构与企业发布只证明其公开声明，不能替代争议结果的独立核验。各国和国际机构来源的region用于渠道覆盖，不自动决定具体事件所属洲。

## 其他聊天交接时沿用现有格式

实际有权限的运行者才能读取并交接其他聊天；登记来源不建立自动跨聊天同步。读取该聊天结构化数据时按事件ID、具体原文URL和已交接记录去重，不根据残留的update_summary直接计算新增。旧日报42条不等于42条当日新消息。

新增线索写入唯一data/lead-inbox批次，再追加registry/lead-inbox.json.inputs，保留已有批次。沿用schema_version、imported_at、origin_chat、discovery_channel、notice、lead_count和leads。每条保留稳定lead_id、title、status=candidate_unverified、真实origin_message_id（确有时才写）、source_urls和reported_claim。区分事件发生时间、原文发布时间和最后核验时间；未核清的不补造。可在reported_claim中说明同一事件的新变化、更正、读取限制及原始稿件归属。其他聊天声称“已读”不能直接复制为本项目source_checks。

网站任务按[auto-editor.md](auto-editor.md)重新核验并记录approved/held/rejected。正式事件更新保留原event_id及事件日期，不复制一份新事件，不把历史补充冒充当日新增；批准、入库、部署分别验收。来源记录和本次候选验收均不代表新增公开新闻。
