# 全球 AI 科技雷达｜GitHub 免费版

在 GitHub Actions 中按北京时间 **07:15、15:15、23:15** 采集公开 AI 信息；23:15 采集完成后，最多向飞书发送 **一份**当天精选简报。程序仅保存原文标题、来源摘要、时间和链接，不调用付费模型或 X API。英文原文不会自动翻译，也不会声称已复现实验。

这是零付费约束下的取舍：每次采集保留最多 60 条候选，按相关词、来源层级、时间与栏目筛选；每日简报最多 5 条。没有合格内容就不发消息。候选和去重记录保存在仓库的 `data/state.json`，无需服务器或数据库。具体的开源项目借鉴见 [开源项目调研](OPEN_SOURCE_REVIEW.md)。

## 已覆盖与缺口

`sources.json` 目前有 17 个公开 RSS/Atom 或官方 sitemap 入口：OpenAI、Google AI、Anthropic 新闻/研究、Codex 与 Claude Code 发布页、Transformers、arXiv、Karpathy 博客与 YouTube、Simon Willison、Sebastian Raschka、Chip Huyen、Two Minute Papers、Hacker News。来源失败会记录在状态和简报里，不能被解释成“没有新闻”。

**X、Facebook、微博和 Reddit 未接入这个免费版。**只有普通账号不能保证稳定、获授权的自动读取；Reddit 官方宣布 RSS 将于 2026-11-13 停用。[Reddit 公告](https://support.reddithelp.com/hc/en-us/articles/54353370049684-Changelog-October-8-2026)。YouTube RSS 提供公开视频更新，无法凭此自动取得任意创作者的完整字幕。其他平台和热点可能漏报。

## 本地查看

在项目根目录运行：

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python main.py --sample
python main.py --check-sources
```

`--sample` 只生成**虚构样例**，写入 `output/report.md` 和 `output/card.json`，不联网、不投递。`--check-sources` 真实读取来源并打印每个来源的状态，但不改 `data/state.json`，也不发飞书。网络检查结果会随运行环境变化。

工作流实际调用 `python main.py --collect` 三次；它把候选保存在 `data/state.json`。`python main.py --dry-run` 可预览当前候选池而不发送；`python main.py --digest` 会在有候选时投递飞书，并记录当天已完成，**同一天再次调用不会重复发送**。手动执行 `--collect`、`--digest` 会改变本地状态，测试效果优先使用 `--sample`。

## 上传与启用

把项目根目录提供的 `github-upload.zip` **解压后的内容**上传到仓库根目录；不要只上传 ZIP。建议用私有仓库，因为 `data/state.json` 会保存候选标题、摘要和链接。不要上传根目录的私人对话 `1111.pdf`、`output/`、`.env` 或任何密钥；发布包已经排除这些文件。

在仓库 **Settings → Secrets and variables → Actions** 中设置两个 Secrets：

| Secret | 用途 |
| --- | --- |
| `FEISHU_WEBHOOK_URL` | 飞书自定义机器人 Webhook；未配置时沿用现有 `BOT_WEBHOOK` |
| `FEISHU_SECRET` | 仅机器人启用签名校验时配置的密钥 |

没有 `LLM_API_KEY`、`X_BEARER_TOKEN` 或数据库账号的要求。第一次在 **Actions → Global AI Tech Radar → Run workflow** 手动运行时，`send_digest` 保持默认关闭，仅采集并检查日志；需要实际验收投递时再手动勾选。定时运行在 23:15 自动完成当天投递。下载 `radar-preview` artifact 查看卡片与报告，并在手机飞书核对显示和原文链接。

每次工作流限时 **10 分钟**，每天计划 3 次。按 31 天上限估算，此项目的定时任务最多 930 计费分钟；标准 Linux 运行器约合 5.58 美元，低于 GitHub Free 的每月 12 美元包含额度。**这不是账户零账单保证**：其他仓库的 Actions、手动重跑及 GitHub 计费规则变化会共用或影响额度。启用前在 GitHub Billing 设置 Actions 的硬预算并开启 **Stop usage when budget limit is reached**，超额时停止运行；持续检查用量。[GitHub 免费额度](https://docs.github.com/en/billing/reference/product-usage-included) · [预算设置](https://docs.github.com/en/billing/how-tos/set-up-budgets) · [运行器价格](https://docs.github.com/en/billing/reference/actions-runner-pricing)

定时任务由 GitHub 调度，可能延迟或丢弃；它不是实时推送。[GitHub 调度说明](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows)。工作流需要对本仓库的 `contents: write` 权限，以保存候选和去重状态；若分支保护禁止机器人推送，状态提交会失败，下一次任务可能重复处理。请先看 Actions 日志再手动重跑。

## 实现边界

- 首次采集只纳入最近 24 小时的内容；之后从来源的最近 72 小时窗口补采。单个订阅源最多读前 30 条，Anthropic sitemap 最多检查近期修改的 8 篇文章；每个请求设置 8 秒超时，避免故障源占满任务时间。
- 采集池最多 60 条，每栏目最多 15 条；每日卡片最多 5 条，每栏目最多 2 条。当天未入选的候选在简报完成后作为已处理条目清除，以免次日重复旧闻。
- 简报直接显示来源原文标题和最多 240 字符摘要。没有可核实的原文依据时，不生成中文解释、提示词或方法步骤。请点开原文检查实验材料和结论。
- 全部来源失败时任务报错；部分失败时保留成功来源，并显示失败状态。飞书接受消息后才更新已处理记录；飞书与 GitHub 状态提交之间没有事务。

## 文件

| 文件 | 作用 |
| --- | --- |
| `main.py` | 采集、候选池、筛选、日简报、去重 |
| `publisher.py` | 飞书 Card 2.0 与响应校验 |
| `sources.json` | 公开来源清单 |
| `data/state.json` | 候选与已处理 ID |
| `.github/workflows/radar.yml` | 北京时间每日三次运行与状态提交 |
| `tests/test_radar.py` | 离线行为检查 |
| `OPEN_SOURCE_REVIEW.md` | 相近开源项目与借鉴边界 |
