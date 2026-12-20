# 平台接口与规则实测笔记

以下是开发过程中对学习网接口行为的整理（仅供技术研究，接口可能随平台更新变化）。

## 1. 登录与 Cookie

- 门户 `menhu.pt.ouchn.cn` 登录后，进入 `lms.ouchn.cn` 会触发统一身份认证（IAM）SSO。
- 导出的 Cookie 需覆盖 `ouchn.cn` 各子域（尤其是 `lms.ouchn.cn` 的会话 Cookie）。
- 部分环境下本机代理会导致偶发 `Connection refused`，脚本运行前会清空 `HTTP(S)_PROXY` 等环境变量，改为直连。

## 2. 学习活动

- `GET /api/course/{cid}/all-activities?activity_types=learning_activities,exams,classrooms`
- `GET /api/course/{cid}/activity-reads-for-user`：返回已有阅读记录（`completeness: full` 表示已完成）。
- `GET /api/course/{cid}/my-completeness`：官方完成度（`study_completeness`）。
- `POST /api/course/activities-read/{activity_id}`：
  - 普通活动（页面、资料、讨论、会议、链接、词汇、问卷、作业等）：`{"completeness":"full"}` 可记为完成。
  - 视频活动（`online_video`）：计分项需要按观看区间上报，单块大小不超过 `min(时长 × 0.5, 100s)`，累计覆盖 ≥ 80% 才会被计入完成；上报时带上真实节奏与 `completeness: "full"` 更稳妥。
  - 非计分视频（`completion_criterion_key = none`）不影响完成度，但可同样补观看记录。

## 3. 考试与判分

- `GET /api/exams/{eid}/distribute` 获取当前试卷（`exam_paper_instance_id` + 题目/选项）。
- 交卷流程：
  1. `POST /api/exams/{eid}/submissions/storage` 创建作答记录，拿到 `submission id`；
  2. `POST /api/exams/{eid}/submissions` 正式提交。
- `GET /api/exams/{eid}/submissions` 返回历史提交与最高分（`score_rule = highest` 的考试可多次重考取最高）。
- `GET /api/exams/{eid}/submissions/{sid}`：`submission_score_data` 含每题得分，可用于反推正确答案。
- 注意：
  - 同一试卷实例 `exam_paper_instance_id` 只能提交一次；重新发卷有 15–20 秒冷却（返回 400 表示上一轮还未释放）。
  - 多选题通常为 `all_correct` 计分，选对部分无分，需要逐组合枚举。
  - 部分题型（连线题 `matching`）的答案可在判分后 `subjects_data` 的子题剩余单选项中直接确认。
  - 随机抽题卷每次 `distribute` 题目会变化，需要按题目 ID 累积题库（答案不变）后再提交。
- 平台对高频请求触发 WAF 限流（HTTP 418 / 429），建议所有 POST 共享一个全局限速器（约 2–3.2 秒/次）。

## 4. 平台限制（无法通过网页/接口完成）

- 英语口语类作业（`mode = english_oral`）：平台要求从 i国开 APP 口语形考入口跳转 FiF 口语训练 APP（学生端）完成，需真人录音并由教师评分；网页与接口无提交入口。
- 含简答/论述/计算题的作业或考试：平台不自动判分，需教师人工评阅。
- 平台不记分的章节自测练习：提交后不产生分数。
- 限次作答的练习/形考：次数用尽后分数锁定。

## 5. 看板

- 服务端：`dashboard/server.mjs` 单端口 HTTP，零外部依赖；数据按 `sharecode` 隔离，内存态存储。
- 推送端：通过 CDP 连接已登录的浏览器读取 Cookie，定时抓取学习网 API，计算完成度/分数并推送到看板 `/api/ingest`。
- 看板支持 `who=a|b` 区分账号，前端左右分栏、5 秒轮询、任务状态与告警展示。
