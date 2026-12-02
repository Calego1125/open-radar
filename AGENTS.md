# 项目执行规则

- 修改 `main.py` 或 `publisher.py` 后运行 `python -m unittest discover -s tests -v`，并检查生成的真实预览。
- 上传前逐项核对提交文件；排除 `1111.pdf`、`output/`、`.env`、`github-upload.zip` 和本机修复脚本。
- 外部来源成功只证明连接；还要核对标题、发布时间、链接及摘要字段。记录失败来源，不把未覆盖说成无动态。
- 先在目标仓库手动运行采集，再核对 `data/state.json` 和 Actions 日志。飞书实际收件前不得声称端到端通过。
- 保持免费配置：标准 Ubuntu runner、单任务 10 分钟上限、每日三次采集和最多一次摘要。
- 每轮长任务结束更新 `GOAL.md` 的进度；验收证据放入 `evidence/`，不保存密钥或完整私人资料。
