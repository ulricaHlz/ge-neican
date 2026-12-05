# 环球时事日报

静态网站。Settings → Pages → Deploy from a branch → main → /(root)。

每日数据保存为 data/YYYY-MM-DD.json，格式为 {"items":[{"region":"亚洲","category":"政治","time":"事件时间","title":"标题","facts":"核心事实","background":"背景","impact":"影响","uncertainty":"核验限制","sources":[{"name":"原始来源","url":"https://example.com"}]}]}。更新 data/index.json 为日期字符串数组（最新在前）。仅发布已核验内容。当前无正式日报数据，自动发布尚未接通。