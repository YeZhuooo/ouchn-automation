#!/usr/bin/env python3
"""国开学习网：把所有未完成的 learning activity 标记为完成。
限速单线程，失败自动退避；视频交给挂机 runner，本脚本只处理非视频类型。
"""
import os as _os
for _k in ('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy'):
    _os.environ.pop(_k, None)

import json, os, random, subprocess, sys, time, urllib.request, urllib.error

BASE = "https://lms.ouchn.cn"
COURSES = [
    (1251907, "创业基础"), (1250955, "形势与政策"), (1251787, "管理英语1"),
    (1251340, "管理学基础"), (1251749, "政治经济学"), (1251490, "会计学概论"),
    (1251569, "经济学基础"), (1250730, "电子商务概论"),
    (1243434, "个人与团队管理"), (1250837, "资源与运营管理"),
]
LOG = "/tmp/ouchn_complete_all.log"
STATUS = "/tmp/ouchn_complete_all_status.json"
EXCLUDE = {"online_video"}  # 视频由挂机 runner 处理



# ===== 共享 POST 限速器（两账号合并限速，防止 WAF 418）=====
import fcntl as _fcntl
_RATE_FILE = "/tmp/ouchn_global_rate.txt"
_RATE_LOCK = "/tmp/ouchn_global_rate.lock"
def wait_post_slot(gap=None):
    if gap is None:
        gap = random.uniform(2.0, 3.2)
    with open(_RATE_LOCK, "a+") as _lf:
        _fcntl.flock(_lf, _fcntl.LOCK_EX)
        try:
            last = float(open(_RATE_FILE).read().strip() or 0)
        except Exception:
            last = 0
        now = time.time()
        slot = max(now, last + gap)
        try:
            open(_RATE_FILE, "w").write(str(slot))
        except Exception:
            pass
        _fcntl.flock(_lf, _fcntl.LOCK_UN)
    wait = slot - now
    if wait > 0:
        time.sleep(wait)

def log(*a):
    line = time.strftime("%H:%M:%S") + " " + " ".join(str(x) for x in a)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


COOKIE_FILE = os.environ.get("OUCHN_COOKIE_FILE", "/tmp/ouchn_a_cookie.txt")

def cookies():
    out = open(COOKIE_FILE, encoding="utf-8").read().strip()
    if len(out) < 100:
        raise RuntimeError(f"cookie file empty: {COOKIE_FILE}")
    return out


class Api:
    def __init__(self, ck):
        self.ck = ck
        self.h = {"cookie": ck, "origin": BASE, "referer": BASE + "/course/1251340/ng"}

    def get(self, path, tries=6):
        for i in range(tries):
            try:
                req = urllib.request.Request(BASE + path, headers={"cookie": self.ck})
                with urllib.request.urlopen(req, timeout=25) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if e.code == 418:
                    w = 20 + i * 20 + random.uniform(0, 5)
                    log("  418 backoff", round(w), "s", path[:60])
                    time.sleep(w)
                else:
                    time.sleep(3 + i * 3)
            except Exception as e:
                log("  GET retry", str(e)[:90])
                time.sleep(4 + i * 4)
        return None

    def post(self, aid, payload, tries=6):
        h = dict(self.h)
        h["content-type"] = "application/json"
        body = json.dumps(payload).encode()
        for i in range(tries):
            try:
                wait_post_slot()
                req = urllib.request.Request(
                    f"{BASE}/api/course/activities-read/{aid}", data=body, method="POST", headers=h
                )
                with urllib.request.urlopen(req, timeout=20) as r:
                    j = json.loads(r.read().decode())
                    return j.get("completeness")
            except urllib.error.HTTPError as e:
                if e.code == 418:
                    w = 25 + i * 25 + random.uniform(0, 8)
                    log("  418 backoff", round(w), "s aid", aid)
                    time.sleep(w)
                else:
                    time.sleep(3 + i * 3)
            except Exception as e:
                log("  POST retry", aid, str(e)[:90])
                time.sleep(5 + i * 5)
        return None


def completeness(api, cid):
    j = api.get(f"/api/course/{cid}/my-completeness")
    if not j:
        return None
    cr = j.get("completed_result", {})
    return {
        "pct": j.get("study_completeness"),
        "done": cr.get("total_completed"),
        "total": cr.get("total_activities"),
        "learning": set(cr.get("completed", {}).get("learning_activity", [])),
        "exam": set(cr.get("completed", {}).get("exam_activity", [])),
    }


def main():
    log("=== complete_all start")
    status = {"courses": {}, "ts": time.time()}
    api = Api(cookies())
    for cid, name in COURSES:
        log("=== course", cid, name)
        acts_j = api.get(f"/api/course/{cid}/all-activities?activity_types=learning_activities,exams,classrooms")
        comp = completeness(api, cid)
        if not acts_j or not comp:
            log("  SKIP: API fail")
            continue
        acts = acts_j.get("learning_activities", [])
        target = [a for a in acts if a["id"] not in comp["learning"] and a.get("type") not in EXCLUDE
                  and a.get("completion_criterion_key") != "none"]
        log("  before", comp["done"], "/", comp["total"], comp["pct"], "% ; target", len(target))
        ok = fail = 0
        for n, a in enumerate(target, 1):
            c = api.post(a["id"], {"completeness": "full"})
            if c == "full":
                ok += 1
            else:
                fail += 1
                log("  FAIL", a["id"], a.get("type"), str(a.get("title", ""))[:30], c)
            if n % 20 == 0:
                log("  progress", n, "/", len(target), "ok", ok, "fail", fail)
            time.sleep(random.uniform(0.4, 1.0))
        comp2 = completeness(api, cid)
        log("  after", comp2 and comp2["done"], "/", comp2 and comp2["total"], comp2 and comp2["pct"], "%")
        status["courses"][str(cid)] = {
            "name": name, "before": comp["pct"], "after": comp2 and comp2["pct"],
            "target": len(target), "ok": ok, "fail": fail,
        }
        status["ts"] = time.time()
        with open(STATUS, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)
        # 每门课后刷新 cookie，避免长时间复用
        try:
            api = Api(cookies())
        except Exception:
            pass
    log("ALL DONE")


if __name__ == "__main__":
    main()
