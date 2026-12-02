# 相近开源项目调研（2026-11-05）

本项目只借鉴公开仓库的架构和运维做法，没有复制其代码或第三方生成的社交媒体数据。目标是让采集、状态和飞书投递都在 GitHub 免费额度内运行，并保留可核对的来源链接。

| 项目 | 已核实的做法 | 本项目的取舍 |
| --- | --- | --- |
| [osmos::feed](https://github.com/osmoscraft/osmosfeed) | 通过 GitHub 仓库、Actions 和缓存文件定时更新，无常驻后端；README 提醒关注 Actions 免费额度。 | 借鉴“仓库文件保存状态”；本项目仅每天运行 3 次，候选保存在 `data/state.json`。其公开 GitHub Pages 页面不适合保存本项目的私人候选数据。 |
| [LearnPrompt AI News Radar](https://github.com/LearnPrompt/ai-news-radar) | 以公开信息源、事件去重和来源状态组织 AI 新闻。 | 借鉴可追溯来源与失败状态；不照搬高频更新或不稳定的社交媒体桥接。 |
| [Alan Turing Institute AI RSS Feeds](https://github.com/alan-turing-institute/ai-rss-feeds) | 生成公司新闻订阅源；用 `--skip-unchanged` 避免无变化提交，并用最少条目检查发现异常空源。 | 工作流已有“无状态变化不提交”；采集保留来源失败状态。其生成的 Anthropic、xAI 等 feed 属**第三方转制**，本机读取未通过，因此未直接纳入正式来源。 |
| [Follow Builders](https://github.com/zarazhangrui/follow-builders) | 集中采集后发布带 `generatedAt` 的公开静态 JSON，使用者不必自行调用 X API。 | 借鉴“发布时刻与新鲜度”理念；该项目曾报告 [X 402](https://github.com/zarazhangrui/follow-builders/issues/68) 和[覆盖缩水](https://github.com/zarazhangrui/follow-builders/issues/92)，生成 feed 的[许可也有疑问](https://github.com/zarazhangrui/follow-builders/issues/97)，故未复制或存储其帖子。 |
| [AI News Brief](https://github.com/frankzch/ai-news-brief) | 多来源、去重、原文追溯，可作长期功能参考。 | PostgreSQL、浏览器登录态和 LLM API 不符合当前 GitHub 免费运行约束，暂不引入。 |

## 落到当前代码的规则

1. **少运行。** `radar.yml` 每天三个计划任务，单任务最多 10 分钟；上午和下午只采集，夜间最多投递一份。
2. **保留状态。** `data/state.json` 只存短摘要、来源、时间、链接与去重 ID；无服务器、数据库或付费推理接口。
3. **来源可审查。** 官方原文、个人博客、社区讨论分层展示；单个来源失败会记录，全部失败会中止当次采集。
4. **不把第三方桥当直连。** RSSHub、公开 X 静态源和网页爬虫只能在许可、稳定性、更新时间都通过实测后作为标注清楚的补充来源；它们不能证明 X、Facebook 或微博已完整覆盖。

参考仓库的运行结果会随平台接口和 GitHub 网络变化；上述结论是设计依据，不是对第三方服务持续可用的保证。
