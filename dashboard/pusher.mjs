// 国开学习进度 pusher（Mac 端）
// 用法: node pusher.mjs <a|b> https://<站点地址> [sharecode]
// 账号 a / b 各自独立：CDP 端口、cookie、考试清单、刷题结果、数据缓存互不共用
// 常用环境变量: ACCOUNT_A_CDP / ACCOUNT_B_CDP、SHARECODE_A / SHARECODE_B、INGEST_TOKEN、
//               COOKIE_A / COOKIE_B、RESULTS_A / RESULTS_B、EXAMS_META_A / EXAMS_META_B、DASHBOARD_URL
// 有人看（站点 30s 内有心跳）→ 5s 采一次推一次；没人看 → 10 分钟一次
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { runtimeFor } from "./runtime.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WHO = (process.argv[2] || process.env.ACCOUNT || "a").toLowerCase() === "b" ? "b" : "a";
const IS_A = WHO === "a";
const env = (k) => process.env[k];
const DATA_FILE = path.join(__dirname, `data-${WHO}.json`);
const CDP = IS_A ? (env("ACCOUNT_A_CDP") || "http://127.0.0.1:9333") : (env("ACCOUNT_B_CDP") || "http://127.0.0.1:9334");
const SITE = (process.argv[3] || env("DASHBOARD_URL") || "").replace(/\/+$/, "");
const SC = process.argv[4] || (IS_A ? env("SHARECODE_A") : env("SHARECODE_B")) || (IS_A ? "ACCOUNT_A_SHARE_CODE" : "ACCOUNT_B_SHARE_CODE");
const KEY = env("INGEST_TOKEN") || "CHANGE_ME_INGEST_TOKEN";
const COOKIE_FILE = IS_A ? (env("COOKIE_A") || "/tmp/ouchn_a_cookie.txt") : (env("COOKIE_B") || "/tmp/ouchn_b_cookie.txt");
const RESULTS_FILE = IS_A ? (env("RESULTS_A") || "/tmp/ouchn_boost_v3_results.json") : (env("RESULTS_B") || "/tmp/ouchn_b_boost_v3_results.json");
const EXAMS_META = IS_A ? (env("EXAMS_META_A") || "/tmp/exams_meta.json") : (env("EXAMS_META_B") || "/tmp/ouchn_b_exams_meta.json");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toTimeString().slice(0, 8), ...a);
const TMP = env("OUCHN_TMP") || "/tmp";

const COURSES = [
  [1251907, "创业基础"], [1250955, "形势与政策"], [1251787, "管理英语1"], [1251340, "管理学基础"],
  [1251749, "政治经济学"], [1251490, "会计学概论"], [1251569, "经济学基础"], [1250730, "电子商务概论"],
  [1243434, "个人与团队管理"], [1250837, "资源与运营管理"],
];
const NAME = Object.fromEntries(COURSES);
const TYPE_MAP = { page: "page", online_video: "video", material: "material", web_link: "link", forum: "forum",
  tencent_meeting: "meeting", homework: "homework", vocabulary: "vocabulary", questionnaire: "questionnaire", virtual_experiment: "virtual" };
const CAT_ORDER = ["page", "video", "material", "link", "forum", "meeting", "homework", "exam", "vocabulary", "questionnaire", "virtual", "other"];

let detail = null;      // id -> {items:[{id,t,title}], exams:[{id,title,sub,f}]}
let reads = {};         // id -> Set(activity_id)
let comp = {};          // id -> {pct, done, total, learning:Set, exam:Set} 官方完成度
let lastDetail = 0, lastReads = 0, lastPush = 0;

async function lmsEval(expr) {
  try {
    const list = await (await fetch(CDP + "/json/list")).json();
    const pages = list.filter((x) => x.type === "page" && (x.url || "").includes("lms.ouchn.cn"));
    const page = pages.find((x) => x.url.includes("/course/")) || pages[0];
    if (!page) return null;
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    return await new Promise((resolve) => {
      let done = false;
      const fin = (v) => { if (!done) { done = true; try { ws.close(); } catch {} resolve(v); } };
      ws.onopen = () => ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression: expr, returnByValue: true, awaitPromise: true } }));
      ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id === 1) fin(m.result?.result?.value ?? null); };
      ws.onerror = () => fin(null);
      setTimeout(() => fin(null), 45000);
    });
  } catch { return null; }
}

let cookieJar = "", cookieAt = 0;
async function refreshCookie() {
  try {
    const list = await (await fetch(CDP + "/json/list")).json();
    const pages = list.filter((x) => x.type === "page" && (x.url || "").includes("lms.ouchn.cn"));
    const page = pages.find((x) => x.url.includes("/course/")) || pages[0];
    if (!page) return;
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((r) => (ws.onopen = r));
    let id = 0; const pend = new Map();
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m.result); pend.delete(m.id); } };
    const send = (method, params = {}) => new Promise((res) => { const i = ++id; pend.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
    const ck = await send("Network.getAllCookies");
    cookieJar = (ck.cookies || []).filter((c) => /ouchn\.cn/.test(c.domain)).map((c) => c.name + "=" + c.value).join("; ");
    cookieAt = Date.now();
    try { ws.close(); } catch {}
  } catch {}
  if (!cookieJar) {
    try { cookieJar = fs.readFileSync(COOKIE_FILE, "utf8").trim(); cookieAt = Date.now(); } catch {}
  }
}
async function apiText(path) {
  if (!cookieJar || Date.now() - cookieAt > 60000) await refreshCookie();
  const r = await fetch("https://lms.ouchn.cn" + path, { headers: { cookie: cookieJar }, signal: AbortSignal.timeout(15000) });
  return await r.text();
}

async function refreshComp() {
  for (const [id] of COURSES) {
    try {
      const j = JSON.parse(await apiText(`/api/course/${id}/my-completeness`));
      const cr = j.completed_result || {};
      comp[id] = {
        pct: j.study_completeness,
        done: cr.total_completed,
        total: cr.total_activities,
        learning: new Set((cr.completed?.learning_activity) || []),
        exam: new Set((cr.completed?.exam_activity) || []),
      };
    } catch {}
  }
}

async function rebuildDetail() {
  const nd = {};
  for (const [id] of COURSES) {
    const a = await apiText(`/api/course/${id}/all-activities?activity_types=learning_activities,exams,classrooms`);
    const r = await apiText(`/api/course/${id}/activity-reads-for-user`);
    try {
      const j = JSON.parse(a);
      captureActMeta(id, j.learning_activities || []);
      nd[id] = {
        items: (j.learning_activities || []).map((x) => ({ id: x.id, t: TYPE_MAP[x.type] || "other", title: x.title || "" })),
        exams: (j.exams || []).map((e) => ({ id: e.id, title: e.title || "", sub: e.subjects_count || 0, f: !!e.is_formative })),
      };
    } catch (e) { log("detail fail", id, e.message); nd[id] = (detail && detail[id]) || { items: [], exams: [] }; }
    try { reads[id] = new Set((JSON.parse(r).activity_reads || []).map((x) => x.activity_id)); } catch {}
  }
  detail = nd; lastDetail = Date.now(); lastReads = Date.now();
  await refreshComp();
  await refreshExamScores();
  log("detail rebuilt");
}

async function refreshReads() {
  for (const [id] of COURSES) {
    const r = await apiText(`/api/course/${id}/activity-reads-for-user`);
    try { reads[id] = new Set((JSON.parse(r).activity_reads || []).map((x) => x.activity_id)); } catch {}
  }
  await refreshComp();
  lastReads = Date.now();
}

let examResults = {};
let lastExamRefresh = 0;
function examResultsNow() { return examResults; }

async function refreshExamScores() {
  try {
    const meta = JSON.parse(fs.readFileSync(EXAMS_META, "utf8"));
    const out = {};
    for (let i = 0; i < meta.length; i += 4) {
      const batch = meta.slice(i, i + 4);
      await Promise.all(batch.map(async (e) => {
        try {
          const t = await apiText(`/api/exams/${e.id}/submissions`);
          if (!t) return;
          const j = JSON.parse(t);
          const has = (j.submissions || []).length > 0;
          const score = j.exam_score != null ? +j.exam_score : null;
          if (has || score != null) out[e.id] = { ok: true, score };
        } catch {}
      }));
      await sleep(120);
    }
    if (Object.keys(out).length) examResults = out;
    lastExamRefresh = Date.now();
  } catch {}
}


// 记录/计算实测速率（项/分），供看板 ETA 使用
let speedHist = [];
function calcSpeed(snap) {
  try {
    let n = 0;
    for (const c of (snap.courses || [])) {
      n += c.done || 0;
      n += (c.exams && c.exams.done) || 0;
    }
    const now = snap.ts || Date.now();
    const last = speedHist[speedHist.length - 1];
    if (!last || now - last[0] >= 4000) speedHist.push([now, n]);
    const cut = now - 30 * 60 * 1000;
    speedHist = speedHist.filter((x) => x[0] >= cut);
    if (speedHist.length > 600) speedHist = speedHist.slice(-600);
    let base = speedHist.find((x) => now - x[0] >= 10 * 60 * 1000);
    if (!base) base = speedHist[0];
    const dtMin = (now - base[0]) / 60000;
    const dn = n - base[1];
    if (dtMin >= 1 && dn > 0) return { rate: Math.round((dn / dtMin) * 100) / 100, items: dn, minutes: Math.round(dtMin * 10) / 10 };
  } catch {}
  return null;
}


// ===== 剩余工作量真实口径（官方完成度 + 刷题题库 + 挂机进度）=====
let actMeta = {};   // courseId -> [{id,key,type,dur}]

function captureActMeta(id, activities) {
  const arr = [];
  for (const a of activities || []) {
    let dur = 0;
    for (const u of (a.uploads || [])) {
      for (const v of (u.videos || [])) dur = Math.max(dur, Number(v.duration || 0));
      if (u.audio && u.audio.duration) dur = Math.max(dur, Number(u.audio.duration || 0));
    }
    arr.push({ id: a.id, key: a.completion_criterion_key || "none", type: a.type, dur });
  }
  actMeta[id] = arr;
}

function examWork(file) {
  let remain = 0, rounds = 0, maxr = 0;
  try {
    const d = JSON.parse(fs.readFileSync(file, "utf8"));
    for (const v of Object.values(d)) {
      if ((v.best || 0) >= 100) continue;
      remain++;
      let r = 0;
      for (const b of Object.values(v.bank || {})) {
        if (b.t === "ms") {
          if (!b.solved) { const c = (1 << ((b.opts && b.opts.length) || 4)) - 1; r = Math.max(r, c - (b.ci || 0)); }
        } else if (b.correct == null) r = Math.max(r, 1);
      }
      if (!r) r = 1;
      rounds += r; maxr = Math.max(maxr, r);
    }
  } catch {}
  const sec = remain ? Math.round(Math.max(maxr * 16, rounds * 5.2) + 30) : 0;
  return { remain, rounds, sec };
}

function watchStats() {
  const out = {};
  for (const lbl of ["a", "b"]) {
    try {
      const j = JSON.parse(fs.readFileSync(`${TMP}/ouchn_watch_${lbl}_stats.json`, "utf8"));
      if (Date.now() / 1000 - (j.ts || 0) < 900) out[lbl] = j;
    } catch {}
  }
  return out;
}

function computeWork() {
  let pendActs = 0, pendVideos = 0, otherPend = 0, pctSum = 0, pctN = 0, offDone = 0, offTotal = 0;
  for (const [id] of COURSES) {
    const cp = comp[id]; if (!cp) continue;
    offDone += cp.done || 0; offTotal += cp.total || 0;
    pendActs += Math.max(0, (cp.total || 0) - (cp.done || 0));
    pctSum += cp.pct || 0; pctN++;
    for (const m of (actMeta[id] || [])) {
      if (cp.learning && cp.learning.has(m.id)) continue;
      if (m.key === "none") continue;
      if (m.type === "online_video" && m.key === "completeness") pendVideos++;
      else otherPend++;
    }
  }
  const ex = examWork(RESULTS_FILE);
  const ws = watchStats();
  const postsLeft = (ws.a && ws.a.posts_left || 0) + (ws.b && ws.b.posts_left || 0);
  const ownLeft = (ws[WHO] && ws[WHO].posts_left || 0);
  const activeAcc = (ws.a ? 1 : 0) + (ws.b ? 1 : 0);
  const watchSec = Math.round(postsLeft * 2.6);            // 两号共享限速：全部清空所需
  const watchSecOwn = Math.round(ownLeft * 2.6 * Math.max(1, activeAcc)); // 本号自己占用的时间
  return {
    pendActs, pendVideos, otherPend, offDone, offTotal,
    officialPct: pctN ? Math.round((pctSum / pctN) * 10) / 10 : null,
    examRemain: ex.remain, examRounds: ex.rounds, examSec: ex.sec,
    watchPosts: postsLeft, watchSec, watchSecOwn,
    estSec: Math.max(ex.sec, watchSec),
    watchA: ws.a || null, watchB: ws.b || null,
  };
}

async function buildSnapshot() {
  const er = examResultsNow();
  const courses = COURSES.map(([id, name]) => {
    const d = (detail && detail[id]) || { items: [], exams: [] };
    const cp = comp[id];
    const rd = reads[id] || new Set();
    const cats = {};
    let done = 0;
    for (const it of d.items) {
      const c = cats[it.t] || (cats[it.t] = { key: it.t, total: 0, done: 0 });
      c.total++;
      if (rd.has(it.id)) { c.done++; done++; }
    }
    const catList = CAT_ORDER.map((k) => cats[k]).filter(Boolean);
    let eDone = 0, qTotal = 0, qDone = 0, sum = 0, sc = 0;
    for (const ex of d.exams) {
      qTotal += ex.sub;
      const r = er[ex.id];
      const doneBy = (cp && cp.exam && cp.exam.has(ex.id)) || (r && r.ok);
      if (doneBy) { eDone++; qDone += ex.sub; }
      if (r && r.score != null) { sum += r.score; sc++; }
    }
    return {
      id, name, done, total: d.items.length, cats: catList,
      exams: { total: d.exams.length, done: eDone, qTotal, qDone, scored: sc, avg: sc ? Math.round(sum / sc) : null },
      official: cp ? { pct: cp.pct, done: cp.done, total: cp.total } : null,
    };
  });
  const lvRaw = await lmsEval(`(function(){try{var s=JSON.parse(localStorage.getItem('gk_auto_view_state')||'null');var tx=document.body?document.body.innerText:'';var u=location.href;var m=u.match(/\\/course\\/(\\d+)/);var hm=tx.match(/(正在挂机[^\\n]{0,50}|正在查看第[^\\n]{0,60}|正在读取缺失[^\\n]{0,30}|正在扫描未完成[^\\n]{0,30}|检查课程章节状态[^\\n]{0,20}|等待DOM稳定[^\\n]{0,10}|正在准备[^\\n]{0,20})/);return JSON.stringify({active:!!(s&&s.isActive),processed:s?s.processedCount:0,url:u,courseId:m?m[1]:null,title:document.title||'',hang:tx.indexOf('停止挂机')>=0,viewRun:tx.indexOf('停止查看')>=0,detail:hm?hm[1]:''});}catch(e){return null}})()`);
  let lv = { active: false, processed: 0, url: "", courseName: "", hang: false, viewRun: false, detail: "" };
  try {
    const o = JSON.parse(lvRaw || "null");
    if (o) lv = { active: !!o.active, processed: o.processed || 0, url: o.url || "", courseName: NAME[o.courseId] || (o.title || "").split(" - ")[0] || "", hang: !!o.hang, viewRun: !!o.viewRun, detail: o.detail || "" };
  } catch {}
  try {
    const st = fs.statSync(`${TMP}/ouchn_exam_run.log`);
    if (Date.now() - st.mtimeMs < 180000) {
      const lines = fs.readFileSync(`${TMP}/ouchn_exam_run.log`, "utf8").trim().split("\n");
      for (let i = lines.length - 1; i >= Math.max(0, lines.length - 40); i--) {
        const m = lines[i].match(/^\d\d:\d\d:\d\d\s+=== exam (\d+) (\d+) (.+?) n=(\d+)/);
        if (m) { lv.exam = { active: true, title: m[3], n: +m[4], id: m[1] }; break; }
      }
    }
  } catch {}
  const rt = runtimeFor(WHO);
  const work = computeWork();
  for (const t of rt.tasks) {
    if (t.state === "done" && work.pendActs > 0 && /补活动|视频/.test(t.name)) {
      t.state = "gap";
      t.detail = `日志显示完成，但官方完成度仍缺 ${work.pendActs} 项`;
    }
  }
  const snapObj = { ts: Date.now(), live: lv, courses, tasks: rt.tasks, alerts: rt.alerts, work };
  snapObj.speed = calcSpeed(snapObj);
  return snapObj;
}

function buildDetailPayload() {
  const er = examResultsNow();
  const out = { courses: {} };
  for (const [id] of COURSES) {
    const d = (detail && detail[id]) || { items: [], exams: [] };
    const rd = reads[id] || new Set();
    out.courses[id] = {
      items: d.items.map((it) => ({ t: it.t, title: it.title, done: rd.has(it.id) })),
      exams: d.exams.map((ex) => ({ id: ex.id, title: ex.title, sub: ex.sub, f: ex.f, score: (er[ex.id] && er[ex.id].ok && er[ex.id].score != null) ? er[ex.id].score : null })),
    };
  }
  return out;
}

async function getViewers() {
  try { const r = await fetch(`${SITE}/api/viewers?sharecode=${SC}&who=${WHO}`, { signal: AbortSignal.timeout(8000) }); const j = await r.json(); return j.viewers || 0; } catch { return 0; }
}

async function push() {
  if (!detail) await rebuildDetail();
  const snapshot = await buildSnapshot();
  const detailPayload = buildDetailPayload();
  const payload = JSON.stringify({ snapshot, detail: detailPayload });
  try {
    const r = await fetch(`${SITE}/api/ingest?sharecode=${SC}&who=${WHO}&key=${KEY}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: payload, signal: AbortSignal.timeout(20000) });
    log("push", r.status, "bytes=" + payload.length, "actsDone=" + snapshot.courses.reduce((a, c) => a + c.done, 0));
  } catch (e) { log("push ERR", e.message); }
  try { fs.writeFileSync(DATA_FILE, JSON.stringify({ snapshot, detail: detailPayload, ts: Date.now() })); } catch {}
}

(async () => {
  log(`pusher[${WHO}] start, site=`, SITE);
  while (true) {
    try {
      const viewers = await getViewers();
      const now = Date.now();
      const due = (viewers > 0 && now - lastPush >= 5000) || (now - lastPush >= 600000);
      if (due) {
        if (!detail || now - lastDetail > 600000) await rebuildDetail();
        else if (now - lastReads > 10000) await refreshReads();
        if (now - lastExamRefresh > 90000) await refreshExamScores();
        await push();
        lastPush = Date.now();
      }
    } catch (e) { log("loop ERR", e.message); }
    await sleep(1000);
  }
})();
