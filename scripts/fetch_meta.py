#!/usr/bin/env python3
"""Build an exams meta json for the other scripts.

Usage:
    python3 fetch_meta.py <cookie_file> <out.json> [course_id ...]

If no course ids are given, uses the default COURSE_IDS below.
"""
import json
import os
import sys
import time
import urllib.request

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)

BASE = "https://lms.ouchn.cn"
DEFAULT_COURSE_IDS = [
    1251907, 1250955, 1251787, 1251340, 1251490,
    1251749, 1251569, 1250730, 1243434, 1250837,
]


def fetch(cookie, cid):
    url = f"{BASE}/api/course/{cid}/all-activities?activity_types=learning_activities,exams,classrooms"
    req = urllib.request.Request(url, headers={"cookie": cookie})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    cookie = open(sys.argv[1], encoding="utf-8").read().strip()
    out_path = sys.argv[2]
    course_ids = [int(x) for x in sys.argv[3:]] or DEFAULT_COURSE_IDS
    out = []
    for cid in course_ids:
        j = fetch(cookie, cid)
        for e in j.get("exams", []):
            out.append({
                "id": e["id"],
                "c": cid,
                "t": e.get("title", ""),
                "n": e.get("subjects_count", 0),
            })
        print(cid, "exams:", len(j.get("exams", [])))
        time.sleep(0.3)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote", out_path, len(out), "exams")


if __name__ == "__main__":
    main()
