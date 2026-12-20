// 国开学习进度看板 · 服务端（单端口 HTTP，无依赖，双账号版）
// - GET /                              看板页面（左右双栏：账号A / 账号B）
// - GET /api/progress?sharecode=XXX    某账号最新快照 + 元信息（页面每 5 秒拉一次）
// - GET /api/progress?sharecode=ALL    两个账号的数据一次返回
// - POST /api/heartbeat                页面心跳（用于判断"有没有人在看"）
// - GET /api/viewers                   当前在线看客数（30 秒窗口）
// - GET /api/detail?sharecode=XXX      某账号细化明细（全部活动标题 + 状态）
// - POST /api/ingest?key=...&sharecode=XXX  Mac 端推送快照（按 sharecode 隔离）
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = +(process.env.PORT || 3000);
const TOKEN = process.env.INGEST_TOKEN || "CHANGE_ME_INGEST_TOKEN";
const SC_A = process.env.SHARECODE_A || "ACCOUNT_A_SHARE_CODE";
const SC_B = process.env.SHARECODE_B || "ACCOUNT_B_SHARE_CODE";
const DEFAULT_SC = SC_A;
const ACCOUNTS = [SC_A, SC_B]; // 两个账号的 sharecode，可用环境变量覆盖
const SC_BY_WHO = { a: SC_A, b: SC_B };

// 按 sharecode 隔离存储（Map 替代原来的单变量）
const snapshots = new Map();
const details = new Map();
const lastIngests = new Map();
let views = [];

const htmlPath = path.join(__dirname, "index.html");

function resolveSc(u) {
  const who = u.searchParams.get("who");
  if (who && SC_BY_WHO[who]) return SC_BY_WHO[who];
  const sc = u.searchParams.get("sharecode");
  if (sc && ACCOUNTS.indexOf(sc) >= 0) return sc; // 本地直连
  return DEFAULT_SC;
}
function stateOf(sc) {
  return { snapshot: snapshots.get(sc) || null, lastIngest: lastIngests.get(sc) || 0 };
}
function allState() {
  const accounts = {};
  ACCOUNTS.forEach((sc) => { accounts[sc] = stateOf(sc); });
  return accounts;
}

const server = http.createServer((req, res) => {
  const u = new URL(req.url || "/", "http://localhost");
  const send = (code, body, type = "application/json; charset=utf-8") => {
    res.writeHead(code, { "Content-Type": type, "Cache-Control": "no-store", "Access-Control-Allow-Origin": "*" });
    res.end(body);
  };
  try {
    if (u.pathname === "/") {
      send(200, fs.readFileSync(htmlPath), "text/html; charset=utf-8");
      return;
    }
    if (u.pathname === "/api/progress") {
      const now = Date.now();
      views = views.filter((t) => now - t < 30000);
      if (u.searchParams.get("sharecode") === "ALL") {
        return send(200, JSON.stringify({ accounts: allState(), viewers: views.length, now }));
      }
      const st = stateOf(resolveSc(u));
      return send(200, JSON.stringify({ snapshot: st.snapshot, lastIngest: st.lastIngest, viewers: views.length, now }));
    }
    if (u.pathname === "/api/heartbeat") {
      views.push(Date.now());
      if (views.length > 2000) views = views.slice(-1000);
      return send(200, '{"ok":true}');
    }
    if (u.pathname === "/api/viewers") {
      const now = Date.now();
      views = views.filter((t) => now - t < 30000);
      return send(200, JSON.stringify({ viewers: views.length }));
    }
    if (u.pathname === "/api/detail") {
      if (u.searchParams.get("sharecode") === "ALL") {
        const all = {};
        ACCOUNTS.forEach((s) => { all[s] = details.get(s) || null; });
        return send(200, JSON.stringify(all));
      }
      return send(200, JSON.stringify(details.get(resolveSc(u)) || null));
    }
    if (u.pathname === "/api/ingest" && req.method === "POST") {
      if (u.searchParams.get("key") !== TOKEN) return send(403, '{"error":"forbidden"}');
      const sc = resolveSc(u);
      let b = "";
      req.on("data", (c) => (b += c));
      req.on("end", () => {
        try {
          const d = JSON.parse(b);
          if (d.snapshot) { snapshots.set(sc, d.snapshot); lastIngests.set(sc, Date.now()); }
          if (d.detail) details.set(sc, d.detail);
          send(200, '{"ok":true}');
        } catch (e) {
          send(400, '{"error":"bad json"}');
        }
      });
      return;
    }
    send(404, '{"error":"not found"}');
  } catch (e) {
    send(500, JSON.stringify({ error: String((e && e.message) || e) }));
  }
});
server.listen(PORT, "0.0.0.0", () => console.log("progress dashboard listening on " + PORT));
