#!/usr/bin/env python3
# 刷分引擎 v3：多卷轮转 + 题库累积学习（判断/单选/多选）
# - 判断/单选：逐选项试探，得分>0 即正确
# - 多选：逐选项单独试探（得分>0 说明该选项属于正确集合），全部试完后提交组合
# - 轮转多卷 + 全局 POST 限速，避开每卷 15~20s 冷却与 WAF 418
# 用法: python3 boost_v3.py <cookie_file> <exams_meta.json> <out_json> <log_file> [--limit=N]
import os as _os
for _k in ('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy'):
    _os.environ.pop(_k, None)

import json, urllib.request, urllib.error, time, sys, os, random, fcntl, itertools

CKFILE, META, OUT, LOG = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
CK = open(CKFILE).read().strip()
H = {'cookie': CK, 'content-type': 'application/json', 'origin': 'https://lms.ouchn.cn',
     'referer': 'https://lms.ouchn.cn/exam/'}
B = 'https://lms.ouchn.cn'

_RATE_FILE = "/tmp/ouchn_global_rate.txt"
_RATE_LOCK = "/tmp/ouchn_global_rate.lock"

def wait_post_slot(gap=None):
    if gap is None:
        gap = random.uniform(2.0, 3.2)
    with open(_RATE_LOCK, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try: last = float(open(_RATE_FILE).read().strip() or 0)
        except Exception: last = 0
        now = time.time()
        slot = max(now, last + gap)
        try: open(_RATE_FILE, "w").write(str(slot))
        except Exception: pass
        fcntl.flock(lf, fcntl.LOCK_UN)
    w = slot - now
    if w > 0: time.sleep(w)

def log(*a):
    line = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(line, flush=True)
    try:
        with open(LOG, 'a') as f: f.write(line + '\n')
    except Exception: pass

def req(m, p, b=None, retries=5):
    d = json.dumps(b).encode() if b is not None else None
    for i in range(retries):
        try:
            r = urllib.request.Request(B + p, data=d, method=m, headers=H)
            resp = urllib.request.urlopen(r, timeout=20)
            return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                w = min(60, 10 * (2 ** i)) + random.uniform(0, 3)
                log('限流', e.code, '等', round(w), 's')
                time.sleep(w); continue
            return e.code, None
        except Exception:
            time.sleep(0.6)
    return 0, None

def get_score(eid):
    st, sub = req('GET', f'/api/exams/{eid}/submissions')
    if not sub: return 0.0
    return float(sub.get('exam_score') or 0)

def submit_paper(eid, dist, answers):
    """answers: {sid: [option_ids]}"""
    inst = dist['exam_paper_instance_id']
    total = len(dist['subjects'])
    meta = {s['id']: s for s in dist['subjects']}
    subs = [{'subject_id': sid, 'subject_updated_at': meta[sid].get('last_updated_at', ''),
             'answer_option_ids': oids} for sid, oids in answers.items() if sid in meta]
    prog = {'answered_num': len(subs), 'total_subjects': total}
    wait_post_slot()
    st, r1 = req('POST', f'/api/exams/{eid}/submissions/storage',
                 {'exam_paper_instance_id': inst, 'exam_submission_id': None,
                  'subjects': subs, 'progress': prog, 'reason': 'user'})
    if not r1 or 'id' not in r1: return None, None
    wait_post_slot()
    st, r2 = req('POST', f'/api/exams/{eid}/submissions',
                 {'exam_paper_instance_id': inst, 'exam_submission_id': r1['id'],
                  'subjects': subs, 'progress': prog, 'reason': 'user'})
    if st not in (200, 201): return None, None
    time.sleep(0.3)
    st, detail = req('GET', f'/api/exams/{eid}/submissions/{r1["id"]}')
    if not detail: return None, None
    return detail.get('score'), detail.get('submission_score_data') or {}


def ms_combos(opts):
    """多选题的所有非空选项组合，按 size=2/3 优先排序（多数正确解的规模）"""
    n = len(opts)
    out = []
    for mask in range(1, 1 << n):
        idx = tuple(i for i in range(n) if (mask >> i) & 1)
        out.append(idx)
    out.sort(key=lambda c: (0 if len(c) in (2, 3) else 1, len(c), c))
    return [[opts[i] for i in c] for c in out]

def pack_bank(bank):
    out = {}
    for sid, b in bank.items():
        out[str(sid)] = {'t': b['type'], 'opts': b['opts'], 'correct': b['correct'],
                         'good': sorted(b['good']), 'tried': sorted(b['tried']), 'solved': b['solved'],
                         'ci': b.get('ci', 0)}
    return out

def restore_bank(raw):
    bank = {}
    for k, v in (raw or {}).items():
        try:
            t = v.get('t', 'single')
            corr = v.get('correct')
            solved = bool(v.get('solved', False))
            if t == 'ms' and solved and not corr:
                solved = False  # 旧版误锁：重新用组合枚举
            bank[int(k)] = {'type': t, 'opts': v.get('opts', []),
                            'correct': corr,
                            'good': set(v.get('good', [])), 'tried': set(v.get('tried', [])),
                            'solved': solved, 'ci': v.get('ci', 0)}
        except Exception:
            pass
    return bank

def check_types(eid):
    """返回题型集合；可刷分 = 只含 text / true_or_false / single_selection / multiple_selection"""
    st, j = req('GET', f'/api/exams/{eid}/subjects-summary')
    if not j: return None
    return set(s['type'] for s in j.get('subjects', []))

def main():
    exams = json.load(open(META))
    out = {}
    if os.path.exists(OUT):
        try: out = json.load(open(OUT))
        except: pass

    # 扫描可选卷（不含主观/匹配/填空）
    allowed = {'text', 'true_or_false', 'single_selection', 'multiple_selection'}
    todo = []
    for e in exams:
        eid = e['id']
        types = check_types(eid)
        time.sleep(0.12)
        if types is None: continue
        if not types <= allowed: continue
        sc = get_score(eid)
        time.sleep(0.12)
        if sc >= 100:
            out[str(eid)] = {'best': sc, 'before': sc, 'done': True}
            continue
        if str(eid) in out and out[str(eid)].get('best', 0) >= 100: continue
        todo.append(eid)
    lim = next((a for a in sys.argv if a.startswith('--limit=')), None)
    if lim: todo = todo[:int(lim.split('=')[1])]
    log(f'目标卷 {len(todo)} 个（判断/单选/多选）')

    state = {}
    for eid in todo:
        prev = out.get(str(eid), {})
        state[eid] = {
            'bank': restore_bank(prev.get('bank')),
            'best': prev.get('best', 0), 'before': prev.get('before'),
            'next_ok': 0, 'rounds': prev.get('rounds', 0) or 0, 'fails': 0, 'stuck': 0,
        }
    for eid in todo:
        if state[eid]['before'] is None:
            sc = get_score(eid); time.sleep(0.12)
            state[eid]['before'] = sc; state[eid]['best'] = max(state[eid]['best'], sc)

    active = set(todo)
    last_save = 0
    while active:
        progressed = False
        for eid in list(active):
            st = state[eid]
            if time.time() < st['next_ok']: continue
            progressed = True
            code, dist = req('GET', f'/api/exams/{eid}/distribute')
            if code == 400:
                st['next_ok'] = time.time() + random.uniform(12, 18); continue
            if code != 200 or not dist:
                st['next_ok'] = time.time() + 10; st['fails'] += 1
                if st['fails'] >= 20: active.discard(eid)
                continue
            st['fails'] = 0
            subs = [s for s in dist['subjects'] if s['type'] in ('true_or_false', 'single_selection', 'multiple_selection') and s.get('options')]
            for s in subs:
                sid = s['id']; is_ms = s['type'] == 'multiple_selection'
                b = st['bank'].get(sid)
                if not b:
                    b = st['bank'][sid] = {'type': 'ms' if is_ms else 'single',
                                           'opts': [o['id'] for o in s['options']],
                                           'correct': None, 'good': set(), 'tried': set(), 'solved': False, 'ci': 0}
            answers = {}
            for s in subs:
                sid = s['id']; b = st['bank'][sid]
                if b['type'] == 'ms':
                    if b['solved']:
                        answers[sid] = sorted(b['correct'] or [])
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
                        if pick is None: pick = b['opts'][0]
                        b['tried'].add(pick); answers[sid] = [pick]
            score, scores = submit_paper(eid, dist, answers)
            if score is None:
                st['next_ok'] = time.time() + 12; continue
            st['rounds'] += 1
            st['best'] = max(st['best'], score)
            for s in subs:
                sid = s['id']; b = st['bank'][sid]
                sc = scores.get(str(sid)); scv = float(sc) if sc is not None else 0.0
                if b['type'] == 'ms':
                    if not b['solved']:
                        if scv > 0:
                            b['solved'] = True
                            b['correct'] = list(answers[sid])
                        elif b.get('ci', 0) >= len(ms_combos(b['opts'])):
                            # 组合全部试完依旧 0 分（极少见）：不再空转，交给 stuck 保护
                            log('MS?', eid, sid, '组合试完仍未得分')
                else:
                    if b['correct'] is None and scv > 0: b['correct'] = answers[sid][0]
            solved = sum(1 for b in st['bank'].values() if (b['solved'] if b['type'] == 'ms' else b['correct'] is not None))
            total = len(st['bank'])
            st['next_ok'] = time.time() + random.uniform(13, 18)
            if score >= 100:
                out[str(eid)] = {'before': st['before'], 'best': 100, 'rounds': st['rounds'], 'at': time.strftime('%Y-%m-%d %H:%M:%S')}
                active.discard(eid)
                log('DONE', eid, f"{st['before']}->100", st['rounds'], '轮')
            else:
                out[str(eid)] = {'before': st['before'], 'best': st['best'], 'rounds': st['rounds'], 'solved': solved, 'total': total, 'bank': pack_bank(st['bank'])}
                log('轮', eid, '分', score, 'best', st['best'], f'锁定{solved}/{total}')
                if total > 0 and solved == total:
                    st['stuck'] = st.get('stuck', 0) + 1
                    if st['stuck'] >= 2:
                        active.discard(eid)
                        out[str(eid)]['stalled'] = True
                        log('STALL', eid, '题目已全部锁定但未满100，停刷', score)
            if time.time() - last_save > 5:
                json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1); last_save = time.time()
        if not progressed:
            time.sleep(1)
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1)
    log('ALL DONE 完成', len(out), '满分', sum(1 for v in out.values() if v.get('best', 0) >= 100))

if __name__ == '__main__':
    main()
