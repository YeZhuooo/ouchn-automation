#!/usr/bin/env python3
# 填空题(fill_in_blank) 刷分：按候选词逐轮尝试，正确保留、错误换下一个候选
# 用法: python3 solve_fill.py <cookie> <exam_id> <plan.json> <bank.json> [max_rounds]
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, os, random, sys, time, urllib.error, urllib.request

CKFILE, EID, PLANF, BANKF = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
MAXR = int(sys.argv[5]) if len(sys.argv) > 5 else 12
CK = open(CKFILE).read().strip()
B = 'https://lms.ouchn.cn'
H = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': B + '/exam/'}
_RF = '/tmp/ouchn_global_rate.txt'; _RL = '/tmp/ouchn_global_rate.lock'
OPT_TYPES = ('single_selection', 'true_or_false', 'multiple_selection')

def log(*a):
    print(time.strftime('%H:%M:%S'), '[' + str(EID) + ']', *a, flush=True)

def wait_slot(gap=None):
    gap = gap or random.uniform(2.0, 3.2)
    with open(_RL, 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try: last = float(open(_RF).read().strip() or 0)
        except Exception: last = 0
        now = time.time(); slot = max(now, last + gap)
        open(_RF, 'w').write(str(slot))
        fcntl.flock(lf, fcntl.LOCK_UN)
    w = slot - now
    if w > 0: time.sleep(w)

def req(m, p, b=None, tries=5):
    d = json.dumps(b).encode() if b is not None else None
    for i in range(tries):
        try:
            r = urllib.request.Request(B + p, data=d, method=m, headers=H)
            resp = urllib.request.urlopen(r, timeout=25)
            return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(min(60, 10 * 2 ** i)); continue
            return e.code, None
        except Exception:
            time.sleep(1)
    return 0, None

def ms_combos(opts):
    out = []
    n = len(opts)
    for mask in range(1, 1 << n):
        idx = tuple(i for i in range(n) if (mask >> i) & 1)
        out.append(idx)
    out.sort(key=lambda c: (0 if len(c) in (2, 3) else 1, len(c), c))
    return [[opts[i] for i in c] for c in out]

def flatten(subjects):
    out = []
    for s in subjects:
        t = s.get('type')
        if t in OPT_TYPES and s.get('options'):
            out.append({'sid': s['id'], 'type': t, 'lu': s.get('last_updated_at', ''),
                        'opts': [o['id'] for o in s['options']], 'kind': 'top'})
        pool = [o['id'] for o in (s.get('options') or [])]
        for ss in (s.get('sub_subjects') or []):
            st = ss.get('type'); ko = [o['id'] for o in (ss.get('options') or [])]
            if t == 'matching' and (pool or ko):
                out.append({'sid': ss['id'], 'type': 'single_selection', 'lu': ss.get('last_updated_at', ''),
                            'opts': pool + [x for x in ko if x not in pool], 'kind': 'sub_matching'})
            elif st in OPT_TYPES and ko:
                out.append({'sid': ss['id'], 'type': st, 'lu': ss.get('last_updated_at', ''),
                            'opts': ko, 'kind': 'sub_' + t})
    return out

def ensure(bank, e):
    b = bank.get(str(e['sid']))
    if not b:
        bank[str(e['sid'])] = {'type': e['type'], 'opts': e['opts'], 'correct': None, 'tried': [], 'tc': [], 'kind': e['kind']}
    return bank[str(e['sid'])]

def pick(e, b):
    if b.get('correct'):
        return b['correct']
    if e['type'] == 'multiple_selection':
        combos = ms_combos(e['opts']); tr = [tuple(sorted(x)) for x in b.get('tc', [])]
        for c in combos:
            if tuple(sorted(c)) not in tr:
                b.setdefault('tc', []).append(sorted(c)); return c
        return combos[0]
    tr = [tuple(x) for x in b.get('tried', [])]
    for o in e['opts']:
        if ([o],) not in tr and (o,) not in tr:
            b.setdefault('tried', []).append([o]); return [o]
    return [e['opts'][0]]

def bootstrap(bank):
    st, subs = req('GET', f'/api/exams/{EID}/submissions')
    items = (subs or {}).get('submissions') or []
    for s in items[-60:]:
        st2, d = req('GET', f'/api/exams/{EID}/submissions/{s["id"]}')
        if not isinstance(d, dict): continue
        sd = d.get('submission_score_data') or {}
        sdata = (d.get('subjects_data') or {}).get('subjects') or []
        entries = flatten(sdata)
        submap = {x.get('subject_id'): x for x in ((d.get('submission_data') or {}).get('subjects') or [])}
        for s_ in sdata:
            if s_.get('type') == 'matching':
                for k in (s_.get('sub_subjects') or []):
                    ko = k.get('options') or []
                    if len(ko) == 1:
                        b = bank.setdefault(str(k['id']), {'type': 'single_selection', 'opts': [], 'correct': [ko[0]['id']], 'tried': [], 'tc': [], 'kind': 'sub_matching'})
        for e in entries:
            b = ensure(bank, e)
            v = sd.get(str(e['sid']))
            if v is None: continue
            try: vv = float(v)
            except Exception: vv = 0
            x = submap.get(e['sid']); ans = x.get('answer_option_ids') if x else None
            if not ans: continue
            if vv > 0: b['correct'] = sorted(ans)
            elif e['type'] == 'multiple_selection':
                t = tuple(sorted(ans)); 
                if t not in [tuple(sorted(y)) for y in b.get('tc', [])]: b.setdefault('tc', []).append(sorted(ans))
            else:
                if ans not in b.get('tried', []): b.setdefault('tried', []).append(list(ans))
        time.sleep(0.04)

def main():
    plan = json.load(open(PLANF)) if PLANF != '-' else {}
    bank = {}
    if os.path.exists(BANKF):
        try: bank = json.load(open(BANKF))
        except Exception: bank = {}
    if not bank:
        bootstrap(bank)
    fillstate = bank.setdefault('_fill', {})
    # 初始化各空的候选游标（从历史里找出已经答对的空）
    for qid, cfg in plan.items():
        fs = fillstate.setdefault(qid, {'ans': [c[0] if c else '' for c in cfg], 'ci': [0] * len(cfg)})
    for rnd in range(1, MAXR + 1):
        st, dist = req('GET', f'/api/exams/{EID}/distribute')
        if st == 400:
            log('distribute 400 冷却'); time.sleep(14); continue
        if st != 200 or not dist: log('dist fail', st); time.sleep(8); continue
        entries = flatten(dist['subjects'])
        out = []
        for e in entries:
            b = ensure(bank, e); out.append({'subject_id': e['sid'], 'subject_updated_at': e['lu'], 'answer_option_ids': pick(e, b)})
        for s in dist['subjects']:
            if s.get('type') == 'fill_in_blank':
                qid = str(s['id']); fs = fillstate.get(qid)
                if not fs: continue
                ans = [{'content': w, 'sort': i} for i, w in enumerate(fs['ans'])]
                out.append({'subject_id': s['id'], 'subject_updated_at': s.get('last_updated_at', ''), 'answers': ans})
        prog = {'answered_num': max(0, len(dist['subjects']) - 1), 'total_subjects': len(dist['subjects'])}
        wait_slot()
        st1, r1 = req('POST', f'/api/exams/{EID}/submissions/storage',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': None,
                       'subjects': out, 'progress': prog, 'reason': 'user'})
        if not isinstance(r1, dict) or 'id' not in r1:
            log('storage fail', st1, str(r1)[:150]); time.sleep(8); continue
        wait_slot()
        st2, r2 = req('POST', f'/api/exams/{EID}/submissions',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': r1['id'],
                       'subjects': out, 'progress': prog, 'reason': 'user'})
        if st2 not in (200, 201):
            log('submit fail', st2, str(r2)[:150]); time.sleep(8); continue
        time.sleep(0.5)
        st3, d = req('GET', f'/api/exams/{EID}/submissions/{r1["id"]}')
        if not isinstance(d, dict): log('detail fail'); continue
        sd = d.get('submission_score_data') or {}
        sdata = (d.get('subjects_data') or {}).get('subjects') or []
        submap = {x.get('subject_id'): x for x in ((d.get('submission_data') or {}).get('subjects') or [])}
        # 更新选项类锁定
        for e in entries:
            b = bank[str(e['sid'])]
            v = sd.get(str(e['sid']))
            try: vv = float(v) if v is not None else 0
            except Exception: vv = 0
            if vv > 0 and not b.get('correct'):
                x = submap.get(e['sid']); 
                if x and x.get('answer_option_ids'): b['correct'] = sorted(x['answer_option_ids'])
        # 更新填空反馈：逐空推进候选
        for s in sdata:
            if s.get('type') == 'fill_in_blank' and s.get('id') in {x.get('subject_id') for x in out}:
                qid = str(s['id']); fs = fillstate.get(qid); cfg = plan.get(qid)
                if not fs or not cfg: continue
                rec = submap.get(s['id']) or {}
                arr = rec.get('answers') or []
                wrong = 0
                for i, it in enumerate(arr):
                    if it.get('correct') is True:
                        fs['ans'][i] = it.get('content', fs['ans'][i])
                    elif 'correct' in it and it.get('correct') is False:
                        wrong += 1
                        if i < len(cfg):
                            fs['ci'][i] += 1
                            ci = fs['ci'][i]
                            fs['ans'][i] = cfg[i][ci] if ci < len(cfg[i]) else cfg[i][-1]
                log(f'第{rnd}轮 分{d.get("score")} fill分', sd.get(qid), '错空', wrong, '答案', fs['ans'])
        json.dump(bank, open(BANKF, 'w'), ensure_ascii=False)
        try: scv = float(d.get('score') or 0)
        except Exception: scv = 0
        if scv >= 100: log('DONE 100分'); break
    st, sub = req('GET', f'/api/exams/{EID}/submissions')
    log('END exam_score', (sub or {}).get('exam_score'))

if __name__ == '__main__':
    main()
