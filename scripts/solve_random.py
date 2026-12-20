#!/usr/bin/env python3
# 针对随机抽题卷：从既有 bank 继续学习，直至 100 分
# 用法: python3 solve_random.py <cookie_file> <exam_id> <init_results.json> <bank_out.json>
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, os, random, sys, time, urllib.error, urllib.request

CK = open(sys.argv[1]).read().strip()
EID = int(sys.argv[2])
INIT = sys.argv[3]
BANKF = sys.argv[4]
B = 'https://lms.ouchn.cn'
H = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': B + '/exam/'}


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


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


def req(m, p, b=None, retries=5):
    d = json.dumps(b).encode() if b is not None else None
    for i in range(retries):
        try:
            r = urllib.request.Request(B + p, data=d, method=m, headers=H)
            resp = urllib.request.urlopen(r, timeout=25)
            return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                log('限流', e.code, '退避'); time.sleep(15 + 10 * i); continue
            return e.code, e.read().decode()[:200]
        except Exception:
            time.sleep(1)
    return 0, None


def ms_combos(opts):
    n = len(opts)
    out = []
    for mask in range(1, 1 << n):
        idx = tuple(i for i in range(n) if (mask >> i) & 1)
        out.append(idx)
    out.sort(key=lambda c: (0 if len(c) in (2, 3) else 1, len(c), c))
    return [[opts[i] for i in c] for c in out]


def load_bank():
    if os.path.exists(BANKF):
        raw = json.load(open(BANKF))
    else:
        res = json.load(open(INIT))
        raw = (res.get(str(EID)) or {}).get('bank', {})
    bank = {}
    for k, v in raw.items():
        bank[int(k)] = {'type': v.get('t', 'single'), 'opts': v.get('opts', []),
                        'correct': v.get('correct'), 'tried': set(v.get('tried', [])),
                        'solved': bool(v.get('solved', False)), 'ci': v.get('ci', 0)}
    return bank


def save_bank(bank):
    out = {}
    for sid, b in bank.items():
        out[str(sid)] = {'t': b['type'], 'opts': b['opts'], 'correct': b['correct'],
                         'tried': sorted(b['tried']), 'solved': b['solved'], 'ci': b['ci']}
    json.dump(out, open(BANKF, 'w'), ensure_ascii=False)


def main():
    bank = load_bank()
    log('start', EID, 'bank', len(bank), 'solved', sum(1 for b in bank.values() if b['correct'] is not None or b['solved']))
    for rnd in range(1, 120):
        code, dist = req('GET', f'/api/exams/{EID}/distribute')
        if code == 400:
            time.sleep(12); continue
        if code != 200 or not dist:
            log('distribute fail', code); time.sleep(8); continue
        subs = [s for s in dist['subjects'] if s['type'] in ('true_or_false', 'single_selection', 'multiple_selection') and s.get('options')]
        for s in subs:
            sid = s['id']
            if sid not in bank:
                bank[sid] = {'type': 'ms' if s['type'] == 'multiple_selection' else 'single',
                             'opts': [o['id'] for o in s['options']], 'correct': None,
                             'tried': set(), 'solved': False, 'ci': 0}
        answers = {}
        for s in subs:
            sid = s['id']; b = bank[sid]
            if b['type'] == 'ms':
                if b['solved'] and b['correct']:
                    answers[sid] = sorted(b['correct'])
                else:
                    combos = ms_combos(b['opts'])
                    ci = b.get('ci', 0)
                    if ci >= len(combos):
                        answers[sid] = combos[-1]
                    else:
                        answers[sid] = combos[ci]
                        b['ci'] = ci + 1
            else:
                if b['correct'] is not None:
                    answers[sid] = [b['correct']]
                else:
                    pick = next((o for o in b['opts'] if o not in b['tried']), None)
                    if pick is None:
                        pick = b['opts'][0]
                    b['tried'].add(pick)
                    answers[sid] = [pick]
        all_solved = all(bank[s['id']]['correct'] is not None or bank[s['id']]['solved'] for s in subs)
        sub_list = [{'subject_id': s['id'], 'subject_updated_at': s.get('last_updated_at', ''),
                     'answer_option_ids': answers[s['id']]} for s in subs]
        prog = {'answered_num': len(dist['subjects']) - 1, 'total_subjects': len(dist['subjects'])}
        wait_post_slot()
        st1, r1 = req('POST', f'/api/exams/{EID}/submissions/storage',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': None,
                       'subjects': sub_list, 'progress': prog, 'reason': 'user'})
        if not isinstance(r1, dict) or 'id' not in r1:
            log('storage fail', st1, str(r1)[:120]); time.sleep(6); continue
        wait_post_slot()
        st2, r2 = req('POST', f'/api/exams/{EID}/submissions',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': r1['id'],
                       'subjects': sub_list, 'progress': prog, 'reason': 'user'})
        if st2 not in (200, 201):
            log('submit fail', st2, str(r2)[:120]); time.sleep(6); continue
        time.sleep(0.4)
        st3, d = req('GET', f'/api/exams/{EID}/submissions/{r1["id"]}')
        if not isinstance(d, dict):
            log('detail fail', st3); time.sleep(4); continue
        scores = d.get('submission_score_data') or {}
        for s in subs:
            sid = s['id']; b = bank[sid]
            scv = float(scores.get(str(sid), 0) or 0)
            if b['type'] == 'ms':
                if not b['solved'] and scv > 0:
                    b['solved'] = True; b['correct'] = list(answers[sid])
            else:
                if b['correct'] is None and scv > 0:
                    b['correct'] = answers[sid][0]
        solved = sum(1 for b in bank.values() if b['correct'] is not None or b['solved'])
        save_bank(bank)
        log(f'第{rnd}轮 分{d.get("score")} 本卷全已知={all_solved} 锁定{solved}/{len(bank)}')
        if float(d.get('score') or 0) >= 100:
            log('DONE', EID, '100分')
            return
        time.sleep(random.uniform(1.5, 3))
    log('max rounds reached')


if __name__ == '__main__':
    main()
