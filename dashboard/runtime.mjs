// 后台任务运行时状态采集：给看板 snapshot 附上 tasks / alerts
// 两个账号共用（按 who 读取对应进程与日志状态）
// 可用环境变量覆盖默认的临时文件路径：
//   OUCHN_TMP（默认 /tmp）、COOKIE_A / COOKIE_B、BOOST_LOG_A / BOOST_LOG_B、
//   RESULTS_A / RESULTS_B、COMPLETE_LOG_A / COMPLETE_LOG_B、WATCH_LOG
import fs from "node:fs";
import { execSync } from "node:child_process";

const TMP = process.env.OUCHN_TMP || "/tmp";

function accountFiles(who) {
  const a = who === "a";
  return {
    cookie: a ? (process.env.COOKIE_A || `${TMP}/ouchn_a_cookie.txt`)
              : (process.env.COOKIE_B || `${TMP}/ouchn_b_cookie.txt`),
    boostLog: a ? (process.env.BOOST_LOG_A || `${TMP}/ouchn_boost_v3.log`)
                : (process.env.BOOST_LOG_B || `${TMP}/ouchn_b_boost_v3.log`),
    boostResults: a ? (process.env.RESULTS_A || `${TMP}/ouchn_boost_v3_results.json`)
                    : (process.env.RESULTS_B || `${TMP}/ouchn_b_boost_v3_results.json`),
    completeLog: a ? (process.env.COMPLETE_LOG_A || `${TMP}/ouchn_complete_all.log`)
                   : (process.env.COMPLETE_LOG_B || `${TMP}/ouchn_b_complete.log`),
    watchLog: process.env.WATCH_LOG || `${TMP}/ouchn_watch_${who}.log`,
  };
}

function isRunning(pattern) {
  try {
    const out = execSync(`pgrep -f ${JSON.stringify(pattern)}`, { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
    return out.split("\n").filter(Boolean).length > 0;
  } catch { return false; }
}
function tailLines(file, n = 6) {
  try {
    const s = fs.readFileSync(file, "utf8").trim();
    return s ? s.split("\n").slice(-n) : [];
  } catch { return []; }
}
function lastLine(file) {
  const t = tailLines(file, 1);
  return (t[0] || "").replace(/^\d{4}-\d{2}-\d{2}\s+/, "").replace(/^\d{2}:\d{2}:\d{2}\s+/, "");
}
function recentProblems(file, minutes = 8, max = 3) {
  const lines = tailLines(file, 80);
  const d = new Date();
  const nowMin = d.getHours() * 60 + d.getMinutes();
  const seen = new Set();
  const out = [];
  for (let i = lines.length - 1; i >= 0 && out.length < max; i--) {
    const l = lines[i];
    if (/\bfail\b/.test(l) && !/\bFAIL\b/.test(l)) continue; // 忽略 ok/fail 统计里的 fail
    if (!/\b418\b|限流|\bERR\b|\bFAIL\b|retry|Connection refused|未就绪|timeout/.test(l)) continue;
    const m = l.match(/(\d{2}):(\d{2}):(\d{2})/);
    if (m) {
      const hm = (+m[1]) * 60 + (+m[2]);
      let diff = Math.abs(nowMin - hm);
      if (diff > 12 * 60) diff = 24 * 60 - diff;
      if (diff > minutes) continue;
    }
    const t = l.replace(/^\d{4}-\d{2}-\d{2}\s+/, "").slice(0, 160);
    if (seen.has(t)) continue;
    seen.add(t); out.push(t);
  }
  return out;
}
function countDone(file) {
  try {
    const j = JSON.parse(fs.readFileSync(file, "utf8"));
    const vals = Object.values(j);
    return { total: vals.length, done: vals.filter((v) => (v.best || v.final || 0) >= 100).length };
  } catch { return null; }
}

export function runtimeFor(who) {
  const tasks = [];
  const alerts = [];
  const F = accountFiles(who);
  const pushTask = (name, pattern, logFile, resultFile) => {
    const running = pattern ? isRunning(pattern) : false;
    const hasLog = !!(logFile && fs.existsSync(logFile));
    const ll = hasLog ? lastLine(logFile) : "";
    let detail = "";
    if (resultFile) {
      const c = countDone(resultFile);
      if (c) detail = `已满分 ${c.done} 卷`;
    }
    if (ll) detail = (detail ? detail + " · " : "") + ll.slice(0, 100);
    const done = /ALL DONE/.test(ll);
    if (!hasLog && !running) detail = "未启动";
    const state = running ? "running" : (done ? "done" : (hasLog ? "stopped" : "idle"));
    tasks.push({ key: name, name, running, done, state, detail: detail || (running ? "运行中" : "—") });
    if (!running && !done && hasLog) {
      alerts.push({ level: "warn", text: `${name} 进程未运行（上次：${ll.slice(0, 80) || "无日志"}）` });
    }
    if (hasLog) {
      for (const p of recentProblems(logFile)) alerts.push({ level: "warn", text: `${name}：${p}` });
    }
  };

  pushTask("刷题", `boost_v3.py ${F.cookie}`, F.boostLog, F.boostResults);
  pushTask("补活动", "complete_activities.py", F.completeLog);
  pushTask("挂机", `watch_videos.py ${F.cookie}`, F.watchLog);
  return { tasks, alerts: alerts.slice(0, 6) };
}
