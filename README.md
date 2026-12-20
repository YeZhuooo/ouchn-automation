<div align="center">

# OUCHN Automation

**国家开放大学学习网（lms.ouchn.cn）学习任务自动化工具集 —— 学习活动 / 视频完成、考试作答辅助、双账号实时进度看板**

[![CI](https://github.com/YeZhuooo/ouchn-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/YeZhuooo/ouchn-automation/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/YeZhuooo/ouchn-automation)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](#-环境要求)
[![Node.js](https://img.shields.io/badge/Node.js-18%2B-339933?logo=node&logoColor=white)](#-环境要求)
[![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)](#-环境要求)
[![author](https://img.shields.io/badge/author-野猪-ff69b4)](#-开源协议)
[![GitHub stars](https://img.shields.io/github/stars/YeZhuooo/ouchn-automation?style=social)](https://github.com/YeZhuooo/ouchn-automation)

[与其它脚本的区别](#-与其它国开脚本的区别) · [功能特性](#-功能特性) · [项目结构](#-项目结构) · [快速开始](#-快速开始) · [配置说明](#️-配置说明) · [工作原理](#-工作原理) · [常见问题](#-常见问题) · [更新日志](CHANGELOG.md) · [平台笔记](docs/PLATFORM_NOTES.md)

</div>

---

> ⚠️ **免责声明**
> 本项目仅用于个人学习管理与技术研究，**不得用于违反平台服务条款、学术诚信规定或任何违法违规用途**。使用本项目产生的一切后果由使用者自行承担。请仅在**你自己拥有合法权限的账号**上使用，并遵守所在学校与平台的规定。

## 🏆 与其它国开脚本的区别

常见的国开脚本分两类：**刷课脚本**（挂视频、看页面、刷活动，但不支持考试）和**大模型答题脚本**（油猴脚本 + 自备 AI API Key，靠模型猜答案，不能保证满分）。
本项目的目标是：**把所有科目全部做到满分**。

| 对比项 | 常见刷课脚本 | 大模型自动答题脚本 | 本项目 |
| --- | --- | --- | --- |
| 学习活动 / 页面 / 视频 | ✅ | ✅ | ✅ |
| 视频覆盖度补到 100% | ⚠️ 多数只到 80% 通过线 | ⚠️ 视实现而定 | ✅ 支持，补到 100% |
| 考试冲到满分 100 分 | ❌ 不支持考试 | ⚠️ 靠模型猜，不能保证满分 | ✅ **所有科目、全部客观题卷做到 100 分** |
| 是否需要 AI API Key | ❌ | ✅ 需自备（付费） | ❌ 不需要，纯利用平台判分反馈 |
| 运行方式 | 浏览器油猴脚本（模拟 DOM 点击） | 浏览器油猴脚本 | 命令行脚本，直接调 HTTP API，可无浏览器运行 |
| 多账号 | 一般单账号 | 一般单账号 | ✅ 双账号完全隔离、可同时并行 |
| 实时进度看板 | ❌ | ❌ | ✅ 左右分栏、ETA 倒计时、任务状态与告警 |
| 限速 / 防风控 | 部分有 | 部分有 | ✅ 全局限速 2–3.2s/次 + 418/429 自动退避 + 多卷轮转避冷却 |

**其它特点：**

- **全科目冲满分**：不只是把视频挂完、活动点完，而是把每门课每一场能自动判分的考试都做到 100 分；不靠题库、不靠大模型。
- **题型全覆盖**：判断、单选、多选、填空题、完形填空（cloze）、材料分析（analysis）、连线题（matching）；固定题卷与随机抽题卷都支持。
- **固定卷反推 + 多选枚举**：从历史提交和逐次判分里反推答案、排除错误选项；多选按组合枚举，`all_correct` 没有部分分也能拿满。
- **随机卷题库学习**：按题目 ID 累积正确答案，多轮抽题覆盖整个题库。
- **填空题候选词迭代**：逐空尝试候选词，答对保留、答错换下一个。
- **硬骨头单独收尾**：次数将尽、题型特殊或多次未满分的卷有专门的收尾脚本兜底，做不了的不空转，原因写清楚。
- **零依赖**：Python 只用标准库、Node 只用内置模块，不需要装任何第三方包。
- **平台限制透明**：口语形考（需 FiF APP 真人录音）、教师人工评分题、不记分自测等做不了的会写明原因，见 [平台笔记](docs/PLATFORM_NOTES.md)。

## ✨ 功能特性

| 模块 | 能力 | 入口脚本 |
| --- | --- | --- |
| 登录与凭证 | 纯 HTTP / 浏览器（CDP）两种方式登录门户，导出学习网 Cookie | `login_http.py` · `login_browser.mjs` |
| 学习活动 | 页面、资料、讨论、会议、链接、词汇、问卷、作业等记为已完成 | `complete_activities.py` |
| 视频 / 音频 | 按平台规则分块上报观看区间，覆盖度补齐到 100% | `watch_videos.py` · `topup_videos.py` · `fix_video_coverage.py` |
| 考试作答辅助 | 基于判分反馈的逐项 / 组合枚举、随机抽题题库学习、填空题候选词迭代 | `boost_v3.py` · `solve_all.py` · `solve_fill.py` · `solve_random.py` · `finish_exam.py` · `submit_plan.py` |
| 进度看板 | 零依赖 Node 服务 + 双账号左右分栏页面，实时展示完成度、分数、任务状态与告警 | `dashboard/` |

- **零第三方依赖**：Python 仅用标准库，Node 仅用内置 `fetch` / `WebSocket`，开箱即用
- **内置限速与退避**：全局 POST 限速（约 2–3.2 秒/次），触发 418 / 429 自动退避
- **双账号隔离**：两个账号的 Cookie、考试清单、刷题结果、推送进程完全独立

## 📂 项目结构

```
.
├── scripts/                  # Python / Node 自动化脚本
│   ├── login_http.py         # 纯 HTTP 登录，导出 cookie
│   ├── login_browser.mjs     # 浏览器（CDP）登录，导出 cookie
│   ├── fetch_meta.py         # 生成考试清单 exams_meta.json
│   ├── complete_activities.py# 完成非视频学习活动
│   ├── watch_videos.py       # 视频挂机（区间上报）
│   ├── topup_videos.py       # 视频覆盖度补齐（补到 100%）
│   ├── fix_video_coverage.py # 修复视频覆盖缺口（补到 100%）
│   ├── boost_v3.py           # 多卷轮转 + 题库累积学习
│   ├── solve_all.py          # 通用客观题（含子题）枚举
│   ├── solve_fill.py         # 填空题按空迭代
│   ├── solve_random.py       # 随机卷题库学习
│   ├── finish_exam.py        # 收尾补分（历史提交答案解析 + 枚举冲满分）
│   └── submit_plan.py        # 按「试卷快照 + 答案计划」一次性提交
├── dashboard/                # 进度看板
│   ├── server.mjs            # 零依赖 HTTP 服务
│   ├── runtime.mjs           # 任务运行状态 / 告警采集
│   ├── pusher.mjs            # 推送端（参数区分账号 a / b，CDP 9333 / 9334）
│   ├── index.html            # 双账号左右分栏页面
│   └── package.json
├── docs/PLATFORM_NOTES.md    # 平台接口与规则实测笔记
├── .github/                  # Issue 表单、PR 模板、CI 语法检查
├── config.example.env        # 环境变量示例
├── CHANGELOG.md              # 更新日志
├── CONTRIBUTING.md           # 贡献指南
├── SECURITY.md               # 安全说明
├── requirements.txt
└── LICENSE
```

## 🔧 环境要求

- **Python 3.9+**（仅标准库，无第三方依赖）
- **Node.js 18+**（内置 `fetch` / `WebSocket`）
- **Microsoft Edge 或 Google Chrome**（看板推送端 / 浏览器登录通过 CDP 读取页面；浏览器路径可用 `BROWSER_BIN` 指定）
- 实测环境：macOS

## 🚀 快速开始

所有脚本默认使用以下临时文件路径（均可通过环境变量修改）：

| 用途 | 账号 A | 账号 B |
| --- | --- | --- |
| Cookie | `/tmp/ouchn_a_cookie.txt` | `/tmp/ouchn_b_cookie.txt` |
| 考试清单 | `/tmp/exams_meta.json` | `/tmp/ouchn_b_exams_meta.json` |
| 刷题结果 | `/tmp/ouchn_boost_v3_results.json` | `/tmp/ouchn_b_boost_v3_results.json` |

### 1. 登录并导出 Cookie

```bash
# 方式一：纯 HTTP（部分账号可能触发验证码）
python3 scripts/login_http.py <学号> <密码> /tmp/ouchn_a_cookie.txt

# 方式二：无头浏览器（自动探测本机 Edge / Chrome，可用 BROWSER_BIN 指定路径）
node scripts/login_browser.mjs <学号> <密码> /tmp/ouchn_a_cookie.txt /tmp/profile-a 9333
```

第二个账号同理，Cookie 存到 `/tmp/ouchn_b_cookie.txt`。

### 2. 生成考试清单

```bash
python3 scripts/fetch_meta.py /tmp/ouchn_a_cookie.txt /tmp/exams_meta.json
# 自定义课程 ID：在命令末尾追加 course_id ...
```

### 3. 完成学习活动与视频

脚本内的 `COURSES` 列表默认是示例课程的 ID，请按自己的课程修改；限速已内置（全局 ~2–3 秒/次）。

```bash
# 非视频学习活动（页面 / 资料 / 讨论 / 作业等）
OUCHN_COOKIE_FILE=/tmp/ouchn_a_cookie.txt python3 scripts/complete_activities.py

# 视频 / 音频按区间上报（真实节奏分块）
python3 scripts/watch_videos.py /tmp/ouchn_a_cookie.txt a

# 覆盖度补齐到 100%
python3 scripts/topup_videos.py /tmp/ouchn_a_cookie.txt /tmp/ouchn_watch_a_state.json
```

### 4. 考试辅助

```bash
# 多卷轮转（推荐）
python3 scripts/boost_v3.py /tmp/ouchn_a_cookie.txt /tmp/exams_meta.json \
  /tmp/ouchn_boost_v3_results.json /tmp/ouchn_boost_v3.log

# 单卷通用枚举（含单选 / 判断 / 多选 / 完形 / 材料分析 / 连线子题）
python3 scripts/solve_all.py /tmp/ouchn_a_cookie.txt <exam_id> /tmp/bank_<exam_id>.json 80

# 填空题
python3 scripts/solve_fill.py /tmp/ouchn_a_cookie.txt <exam_id> <plan.json> /tmp/fill_bank.json 12
```

> 触发平台限流（HTTP 418 / 429）时脚本会自动退避；请勿提高并发或缩短间隔。

### 5. 启动看板

```bash
cd dashboard
INGEST_TOKEN=your-ingest-token \
SHARECODE_A=demo-a SHARECODE_B=demo-b \
node server.mjs            # 默认 http://localhost:3000
```

推送端需要本机打开一个已登录学习网的 Edge 调试实例（账号 A 端口 9333、账号 B 端口 9334）。
一个 pusher 管一个账号，用第一个参数区分 `a` / `b`，两份可同时跑：

```bash
cd dashboard
DASHBOARD_URL=http://localhost:3000 SHARECODE_A=demo-a INGEST_TOKEN=your-ingest-token \
  node pusher.mjs a
DASHBOARD_URL=http://localhost:3000 SHARECODE_B=demo-b INGEST_TOKEN=your-ingest-token \
  node pusher.mjs b
```

## ⚙️ 配置说明

复制 `config.example.env` 为 `.env` 或在 shell 中直接导出，常用环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PORT` | `3000` | 看板服务端口 |
| `INGEST_TOKEN` | `CHANGE_ME_INGEST_TOKEN` | 推送端写入看板的口令（**务必修改**） |
| `SHARECODE_A` / `SHARECODE_B` | `ACCOUNT_A_SHARE_CODE` / `ACCOUNT_B_SHARE_CODE` | 两个账号的看板访问码 |
| `ACCOUNT_A_CDP` / `ACCOUNT_B_CDP` | `http://127.0.0.1:9333` / `:9334` | 两个账号浏览器的 CDP 调试地址 |
| `DASHBOARD_URL` | `http://localhost:3000` | 推送端上报地址 |
| `OUCHN_TMP` | `/tmp` | 临时文件（Cookie / 日志 / 结果）目录 |
| `COOKIE_A` / `COOKIE_B` | `/tmp/ouchn_a_cookie.txt` / `/tmp/ouchn_b_cookie.txt` | Cookie 文件路径 |
| `RESULTS_A` / `RESULTS_B` | `/tmp/ouchn_boost_v3_results.json` / `/tmp/ouchn_b_boost_v3_results.json` | 刷题结果文件路径 |
| `EXAMS_META_A` / `EXAMS_META_B` | `/tmp/exams_meta.json` / `/tmp/ouchn_b_exams_meta.json` | 考试清单路径 |

## 🧠 工作原理

```
┌─────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│  login_*.py │ → │ fetch_meta.py│ → │ complete_* / │ → │ boost_v3 /   │
│  导出 Cookie │   │  考试清单     │   │ watch_videos │   │ solve_* 刷卷  │
└─────────────┘   └──────────────┘   └──────────────┘   └──────┬───────┘
                                                               │ 全局限速 2~3.2s/次
┌──────────────────────────────────────────────────────────────▼───────┐
│                     lms.ouchn.cn（学习网 HTTP API）                    │
└──────────────────────────────────────────────────────────────┬───────┘
                                                               │ Cookie / 完成度 / 分数
┌─────────────┐   CDP 9333/9334   ┌──────────────┐   POST /api/ingest   ┌──────────────┐
│  Edge 浏览器 │ ───────────────→ │ pusher.mjs a/b│ ───────────────────→ │ server.mjs   │
│  已登录学习网  │                  └──────────────┘                      │ + index.html │
└─────────────┘                                                        └──────────────┘
```

- **视频**：计分视频需累积观看 ≥ 80%，按 `min(时长 × 0.5, 100s)` 分块上报观看区间；`topup_videos.py` / `fix_video_coverage.py` 把覆盖度补到 100%
- **考试**：平台按最高分计、可重考；利用每次判分的每题得分反推正确答案，多选逐组合枚举，随机抽题卷按题目 ID 累积题库
- **看板**：页面 5 秒轮询快照；有人看时推送端 5 秒采一次，没人看时 10 分钟一次；支持 `who=a|b` 两账号左右分栏与告警

更多接口细节与平台限制见 [docs/PLATFORM_NOTES.md](docs/PLATFORM_NOTES.md)。

## ❓ 常见问题

<details>
<summary><b>遇到 HTTP 418 / 429 怎么办？</b></summary>

平台 WAF 限流。脚本已内置全局 POST 限速（约 2–3.2 秒/次）和退避；不要提高并发或缩短间隔，等一会儿会自动恢复。
</details>

<details>
<summary><b>本机开了代理，脚本报 Connection refused？</b></summary>

脚本启动时会清空 `HTTP(S)_PROXY` 等环境变量改为直连，一般无需额外处理。
</details>

<details>
<summary><b>哪些任务无法通过接口完成？</b></summary>

英语口语类作业（`mode = english_oral`）需要 FiF 口语训练 APP 真人录音并由教师评分，网页与接口无提交入口；含简答 / 论述 / 计算题的作业或考试需教师人工评阅；不记分的章节自测提交后不产生分数；限次作答的练习次数用尽后分数锁定。
</details>

<details>
<summary><b>两个账号会互相影响吗？</b></summary>

不会。两个账号各自使用独立的 Cookie、考试清单、结果文件与推送进程，看板按 `sharecode` 隔离存储。
</details>

## 🤝 贡献

欢迎 Issue 和 PR！提交前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 📄 开源协议

[MIT](LICENSE) © 2026 野猪

---

<div align="center">

**如果这个项目对你有帮助，请点个 ⭐ Star 支持一下！**

</div>
