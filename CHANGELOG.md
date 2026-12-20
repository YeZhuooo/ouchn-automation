# 更新日志

## v0.1.0（2026-12-20）

首个开源版本。

### 新增

- **登录**：纯 HTTP（`login_http.py`）与浏览器 CDP（`login_browser.mjs`）两种方式导出 Cookie
- **学习活动**：`complete_activities.py` 完成页面 / 资料 / 讨论 / 作业等非视频活动
- **视频**：`watch_videos.py` 分块上报观看区间，`topup_videos.py` / `fix_video_coverage.py` 把覆盖度补到 100%
- **考试**：`boost_v3.py` 多卷轮转 + 题库累积学习，`solve_all.py` 通用客观题（含子题）枚举，`solve_fill.py` 填空题候选词迭代，`solve_random.py` 随机卷题库学习，`finish_exam.py` / `submit_plan.py` 收尾补分
- **看板**：`dashboard/` 零依赖 Node 服务 + 双账号左右分栏页面 + 合并版推送端 `pusher.mjs`（参数区分 `a` / `b`）
- **文档与社区**：README、`docs/PLATFORM_NOTES.md`、`CONTRIBUTING.md`、`SECURITY.md`、Issue 表单与 PR 模板、CI 语法检查
