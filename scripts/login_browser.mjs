// 浏览器（CDP）登录：启动无头 Edge / Chrome → 门户登录 → 进入学习网 → 导出 cookie
// 用法: node login_browser.mjs <学号> <密码> <cookie输出文件> <profile目录> [CDP端口，默认9333]
// 浏览器路径可用环境变量 BROWSER_BIN 指定；未指定时依次尝试 Edge / Chrome 的常见安装位置
import { spawn } from "node:child_process";
import fs from "node:fs";

const [user, pass, outFile, profileDir, portArg] = process.argv.slice(2);
if (!user || !pass || !outFile || !profileDir) {
  console.error("用法: node login_browser.mjs <学号> <密码> <cookie输出文件> <profile目录> [CDP端口]");
  process.exit(1);
}
const PORT = portArg || "9333";
const CDP = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toTimeString().slice(0, 8), ...a);

const BROWSER_BIN = process.env.BROWSER_BIN || [
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/microsoft-edge",
  "/usr/bin/google-chrome",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
].find((p) => fs.existsSync(p));
if (!BROWSER_BIN) {
  console.error("未找到 Edge / Chrome，请用环境变量 BROWSER_BIN 指定浏览器可执行文件路径");
  process.exit(1);
}

const browser = spawn(BROWSER_BIN, [
  "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profileDir}`,
  "--no-first-run", "--no-default-browser-check",
  "--disable-gpu", "--disable-gpu-compositing", "--disable-software-rasterizer",
  "--no-sandbox", "--disable-dev-shm-usage",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
  "--window-size=1440,900", "--lang=zh-CN", "about:blank",
], { detached: true, stdio: "ignore" });
browser.unref();

async function waitCDP() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(CDP + "/json/version");
      if (r.ok) return;
    } catch {}
    await sleep(500);
  }
  throw new Error("edge cdp not ready");
}

async function main() {
  await waitCDP();
  const t = await (await fetch(CDP + "/json/new?url=about:blank", { method: "PUT" })).json();
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let seq = 0; const pend = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m.result); pend.delete(m.id); } };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const i = ++seq; pend.set(i, res);
    ws.send(JSON.stringify({ id: i, method, params }));
    setTimeout(() => { if (pend.has(i)) { pend.delete(i); res(null); } }, 15000);
  });
  const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); return r && r.result ? r.result.value : null; };

  await send("Page.enable");
  await send("Network.enable");
  await send("Page.navigate", { url: "https://menhu.pt.ouchn.cn" });
  await sleep(6000);
  log("url", await ev("location.href"));

  const filled = await ev(`(()=>{
    const setV=(el,v)=>{const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;setter.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))};
    const n=document.querySelector('input[name="name"], input[placeholder*="账号"], input[placeholder*="学号"], input[id*="name"]');
    const p=document.querySelector('input[name="pwd"], input[type="password"]');
    if(!n||!p) return 'nofields';
    setV(n,${JSON.stringify(user)}); setV(p,${JSON.stringify(pass)});
    const c=document.querySelector('#agreeCheckBox'); if(c && !c.checked) c.click();
    return 'filled '+n.value;
  })()`);
  log("fill", filled);
  await sleep(500);
  const clicked = await ev(`(()=>{const b=[...document.querySelectorAll('button,a,input[type=submit],div')].find(x=>/登\\s*录/.test((x.innerText||x.value||'').trim()));if(!b)return 'nobtn';b.click();return 'clicked '+((b.innerText||'').trim().slice(0,10))})()`);
  log("click", clicked);
  await sleep(8000);
  log("url after login", await ev("location.href"));
  const txt = await ev("(document.body.innerText||'').slice(0,200)");
  log("page", String(txt).replace(/\n/g, " | ").slice(0, 160));

  await send("Page.navigate", { url: "https://lms.ouchn.cn/user/courses#/" });
  await sleep(9000);
  log("lms url", await ev("location.href"));
  log("lms txt", String(await ev("(document.body.innerText||'').slice(0,150)")).replace(/\n/g, " | ").slice(0, 140));

  const ck = await send("Network.getAllCookies");
  const cs = (ck.cookies || []).filter((c) => /ouchn\.cn/.test(c.domain)).map((c) => `${c.name}=${c.value}`).join("; ");
  fs.writeFileSync(outFile, cs);
  const names = (ck.cookies || []).filter((c) => /ouchn\.cn/.test(c.domain) && /lms\.ouchn\.cn/.test(c.domain)).map((c) => c.name);
  log("cookie bytes", cs.length, "lms cookies", names.length, names.slice(0, 6).join(","));
  try { ws.close(); } catch {}
}

try {
  await main();
} catch (e) {
  log("ERR", e.message);
}
try { process.kill(browser.pid, "SIGKILL"); } catch {}
// 杀掉同 profile 的残余子进程
try {
  const { execSync } = await import("node:child_process");
  execSync(`pkill -9 -f ${JSON.stringify(profileDir)}`, { stdio: "ignore" });
} catch {}
process.exit(0);
