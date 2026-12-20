#!/usr/bin/env python3
# 通用：按「试卷快照 + 答案计划」提交一次考试
# 用法: python3 submit_plan.py <cookie_file> <exam_id> <paper.json> <plan.json>
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, random, sys, time, urllib.error, urllib.request

CK = open(sys.argv[1]).read().strip()
EID = int(sys.argv[2])
PAPER = json.load(open(sys.argv[3]))
PLAN = {int(k): v for k, v in json.load(open(sys.argv[4])).items()}  # {sid: [opt ids] 或 {content: str}}
B = 'https://lms.ouchn.cn'
H = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': B + '/exam/'}


def wait_post_slot(gap=None):
    if gap is None:
        gap = random.uniform(2.0, 3.2)
    with open('/tmp/ouchn_global_rate.lock', 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            last = float(open('/tmp/ouchn_global_rate.txt').read().strip() or 0)
        except Exception:
            last = 0
        now = time.time()
        slot = max(now, last + gap)
        open('/tmp/ouchn_global_rate.txt', 'w').write(str(slot))
        fcntl.flock(lf, fcntl.LOCK_UN)
    if slot > now:
        time.sleep(slot - now)


def req(m, p, b=None, retries=4):
    d = json.dumps(b).encode() if b is not None else None
    for i in range(retries):
        try:
            r = urllib.request.Request(B + p, data=d, method=m, headers=H)
            resp = urllib.request.urlopen(r, timeout=25)
            return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(15 + 10 * i)
                continue
            return e.code, e.read().decode()[:300]
        except Exception:
            time.sleep(1)
    return 0, None


def main():
    subs = []
    answered_top = 0
    for s in PAPER['subjects']:
        sid = s['id']
        if sid not in PLAN:
            continue
        v = PLAN[sid]
        if isinstance(v, dict):
            subs.append({'subject_id': sid, 'subject_updated_at': s.get('last_updated_at', ''),
                         'answer_content': v['content']})
        else:
            subs.append({'subject_id': sid, 'subject_updated_at': s.get('last_updated_at', ''),
                         'answer_option_ids': v})
        answered_top += 1
    print('prepared', len(subs), 'entries for', answered_top, 'subjects')
    inst = PAPER['exam_paper_instance_id']
    prog = {'answered_num': min(answered_top, len(PAPER['subjects']) - 1), 'total_subjects': len(PAPER['subjects'])}
    wait_post_slot()
    st1, r1 = req('POST', f'/api/exams/{EID}/submissions/storage',
                  {'exam_paper_instance_id': inst, 'exam_submission_id': None,
                   'subjects': subs, 'progress': prog, 'reason': 'user'})
    print('storage', st1, str(r1)[:200])
    if not isinstance(r1, dict) or 'id' not in r1:
        return
    wait_post_slot()
    st2, r2 = req('POST', f'/api/exams/{EID}/submissions',
                  {'exam_paper_instance_id': inst, 'exam_submission_id': r1['id'],
                   'subjects': subs, 'progress': prog, 'reason': 'user'})
    print('submit', st2, str(r2)[:200])
    time.sleep(1)
    st3, d = req('GET', f'/api/exams/{EID}/submissions/{r1["id"]}')
    if isinstance(d, dict):
        print('score', d.get('score'))
        ssd = d.get('submission_score_data') or {}
        print('zero', [(k, v) for k, v in ssd.items() if float(v or 0) <= 0])


if __name__ == '__main__':
    main()
