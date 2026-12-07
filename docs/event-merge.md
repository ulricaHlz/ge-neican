# 已发布重复事件的安全合并

并行编辑可能对同一事件建立不同event_id。不能仅凭相似标题自动合并，也不能删除或改写已处理批准和回执。

实际比较两个公开条目的具体行动、主体、日期、来源与实质进展，确认同一事件后，在data/event-merges创建唯一JSON。严格仅含target_event_id（最先发布的编号）、duplicate_event_id、target_hash、duplicate_hash（用pipeline/event_merge.py的record_hash计算实际完整记录）、reviewed_by、真实含时区reviewed_at、reason。不能夹带新事实或替换正文。新事实必须另走完整新闻核验。

程序要求两条均已公开、A/B核验、同一事件日期/地区/类别且有共同来源链接；哈希不符说明记录已变化，需重新读两条并新交接，不能覆盖旧请求或强制合并。合并保留首次ID、日期、发布时间和正文，只汇集已有来源、记录合并修订；完整保留原两条记录到event-merge-runs，旧批准与publication不变。被合并ID进入event-aliases，之后禁止再次建档，需使用现有编号更新。

请求触发既有Publish reviewed news，在批准入库后执行合并，再构建网站/Feed。公开日档仅展示一条；旧文章链接生成指向现有事件的跳转页，兼容已缓存订阅链接。阅读器已经存下的旧重复条目可能继续保留，不能声称服务器移除后手机缓存必定消失。部署后核对网站日档、RSS仅一条及旧链接可达，合并不是新增新闻数量。
