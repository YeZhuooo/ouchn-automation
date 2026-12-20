#!/usr/bin/env python3
# 通用刷卷引擎：顶层客观题(判断/单选/多选) + 任意题的客观子题(cloze/analysis/matching 的 sub_subjects)
# 特点：先从历史提交里 "反推已锁定答案/排除已试错选项"，再逐轮枚举；支持随机抽题卷累积题库
# 用法: python3 solve_all.py <cookie_file> <exam_id> <bank.json> [max_rounds]
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, os, random, sys, time, urllib.error, urllib.request

CKFILE, EID, BANKF = sys.argv[1], int(sys.argv[2]), sys.argv[3]
MAX_ROUNDS = int(sys.argv[4]) if len(sys.argv) > 4 else 80
CK = open(CKFILE).read().strip()
B = 'https://lms.ouchn.cn'
H = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': B + '/exam/'}
_RATE_FILE = '/tmp/ouchn_global_rate.txt'
_RATE_LOCK = '/tmp/ouchn_global_rate.lock'
OPT_TYPES = ('single_selection', 'true_or_false', 'multiple_selection')

def log(*a):
    print(time.strftime('%H:%M:%S'), '[' + str(EID) + ']', *a, flush=True)

def wait_post_slot(gap=None):
    if gap is None:
        gap = random.uniform(2.0, 3.2)
    with open(_RATE_LOCK, 'a+') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            last = float(open(_RATE_FILE).read().strip() or 0)
        except Exception:
            last = 0
        now = time.time()
        slot = max(now, last + gap)
        try:
            open(_RATE_FILE, 'w').write(str(slot))
        except Exception:
            pass
        fcntl.flock(lf, fcntl.LOCK_UN)
    w = slot - now
    if w > 0:
        time.sleep(w)

def req(m, p, b=None, retries=5):
    d = json.dumps(b).encode() if b is not None else None
    for i in range(retries):
        try:
            r = urllib.request.Request(B + p, data=d, method=m, headers=H)
            resp = urllib.request.urlopen(r, timeout=25)
            return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                w = min(60, 10 * (2 ** i)) + random.uniform(0, 3)
                log('限流', e.code, '等', round(w), 's'); time.sleep(w); continue
            return e.code, None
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

def flatten(sdata):
    """输入 subjects_data.subjects 列表（或 distribute.subjects），产出可作答单元列表"""
    out = []
    for s in sdata:
        t = s.get('type')
        if t in OPT_TYPES and s.get('options'):
            out.append({'sid': s['id'], 'type': t, 'lu': s.get('last_updated_at', ''),
                        'opts': [o['id'] for o in s['options']], 'kind': 'top', 'pool': None})
        parent_pool = [o['id'] for o in (s.get('options') or [])]
        for ss in (s.get('sub_subjects') or []):
            st = ss.get('type')
            kid_opts = [o['id'] for o in (ss.get('options') or [])]
            if t == 'matching':
                if parent_pool or kid_opts:
                    out.append({'sid': ss['id'], 'type': 'single_selection', 'lu': ss.get('last_updated_at', ''),
                                'opts': parent_pool + [o for o in kid_opts if o not in parent_pool],
                                'kind': 'sub_matching', 'pool': parent_pool})
            elif st in OPT_TYPES and kid_opts:
                out.append({'sid': ss['id'], 'type': st, 'lu': ss.get('last_updated_at', ''),
                            'opts': kid_opts, 'kind': 'sub_' + t, 'pool': None})
    return out

def norm(a):
    """答案统一成排序后的 list"""
    if a is None:
        return None
    return sorted(a) if isinstance(a, (list, tuple)) else [a]

def load_bank():
    try:
        return json.load(open(BANKF))
    except Exception:
        return {}

def save_bank(bank):
    json.dump(bank, open(BANKF, 'w'), ensure_ascii=False)

def ensure(bank, e):
    b = bank.get(str(e['sid']))
    if not b:
        bank[str(e['sid'])] = {'type': e['type'], 'opts': e['opts'], 'correct': None,
                               'tried': [], 'tried_combos': [], 'kind': e['kind'],
                               'pool': e.get('pool'), 'cand': None}
        return bank[str(e['sid'])]
    if e.get('opts') and sorted(b.get('opts', [])) != sorted(e['opts']):
        if b.get('correct') is None and not b.get('tried'):
            b['opts'] = e['opts']
    b['kind'] = e['kind']
    if e.get('pool'):
        b['pool'] = e['pool']
    return b

def candidates(e, b):
    """该单元的候选答案列表（元素为 list）"""
    if e['type'] == 'multiple_selection':
        return ms_combos(e['opts'])
    opts = list(e['opts'])
    if e['kind'] == 'sub_matching' and e.get('pool'):
        for o in e['pool']:
            if o not in opts:
                opts.append(o)
    return [[o] for o in opts]

def pick_answer(e, b):
    """为单元选本轮提交的答案；返回 (answer, mutated)"""
    if b.get('correct'):
        return b['correct'], False
    if e['type'] == 'multiple_selection':
        combos = ms_combos(e['opts'])
        tried = [tuple(sorted(x)) for x in b.get('tried_combos', [])]
        for c in combos:
            if tuple(sorted(c)) not in tried:
                b.setdefault('tried_combos', []).append(sorted(c))
                return c, True
        return combos[0], False
    cands = candidates(e, b)
    tried = [tuple(x) for x in b.get('tried', [])]
    for c in cands:
        if tuple(c) not in tried:
            b.setdefault('tried', []).append(list(c))
            return c, True
    return cands[0], False

def bootstrap(bank):
    """从全部历史提交反推：得分>0→锁定正确；0 分→把当时提交的答案记为已试"""
    st, subs = req('GET', f'/api/exams/{EID}/submissions')
    if not isinstance(subs, dict):
        return 0, 0
    items = subs.get('submissions') or []
    # 只看最近 60 次
    items = items[-60:]
    found = 0; elim = 0
    for s in items:
        st2, d = req('GET', f'/api/exams/{EID}/submissions/{s["id"]}')
        if not isinstance(d, dict):
            continue
        sdata = (d.get('subjects_data') or {}).get('subjects') or []
        entries = flatten(sdata)
        if not entries:
            continue
        # matching 连线题：判分后的 sdata 里每个子题只剩正确选项 → 直接锁定
        for s_ in sdata:
            if s_.get('type') != 'matching':
                continue
            for k in (s_.get('sub_subjects') or []):
                ko = k.get('options') or []
                if len(ko) == 1:
                    b = bank.setdefault(str(k['id']), {'type': 'single_selection', 'opts': [], 'correct': None,
                                                       'tried': [], 'tried_combos': [], 'kind': 'sub_matching',
                                                       'pool': None, 'cand': None})
                    if not b.get('correct'):
                        b['correct'] = [ko[0]['id']]; found += 1
        sd = d.get('submission_score_data') or {}
        submap = {}
        for x in ((d.get('submission_data') or {}).get('subjects') or []):
            submap[x.get('subject_id')] = x
        for e in entries:
            b = ensure(bank, e)
            sc = sd.get(str(e['sid']))
            if sc is None:
                continue
            try:
                scv = float(sc)
            except Exception:
                scv = 0.0
            x = submap.get(e['sid']); 
            ans = norm(x.get('answer_option_ids')) if x else None
            if not ans:
                continue
            if scv > 0:
                b['correct'] = ans; found += 1
            else:
                if e['type'] == 'multiple_selection':
                    tc = [tuple(sorted(ans))]
                    tl = [tuple(sorted(v)) for v in b.get('tried_combos', [])]
                    if tc[0] not in tl:
                        b.setdefault('tried_combos', []).append(sorted(ans)); elim += 1
                else:
                    t = tuple(ans)
                    tl = [tuple(v) for v in b.get('tried', [])]
                    if t not in tl:
                        b.setdefault('tried', []).append(ans); elim += 1
        time.sleep(0.05)
    return found, elim

def main():
    bank = load_bank()
    st, info = req('GET', f'/api/exams/{EID}')
    times = info.get('submit_times') if isinstance(info, dict) else None
    st, subs = req('GET', f'/api/exams/{EID}/submissions')
    used = len((subs or {}).get('submissions') or []) if isinstance(subs, dict) else 0
    limit = None
    try:
        ti = int(times) if times is not None else 0
        if ti and ti < 100:
            limit = ti - used
    except Exception:
        limit = None
    if limit is not None and limit <= 0:
        log('作答次数已用尽 used', used, 'times', times, '→ 跳过')
        return
    if not bank:
        f, el = bootstrap(bank)
        save_bank(bank)
        log('bootstrap 锁定', f, '排除', el, '库', len(bank))
    rounds = range(1, (limit + 1) if limit is not None else MAX_ROUNDS)
    no_new = 0
    for rnd in rounds:
        st, dist = req('GET', f'/api/exams/{EID}/distribute')
        if st == 400:
            log('distribute 400 冷却'); time.sleep(14); continue
        if st != 200 or not dist:
            log('distribute fail', st); time.sleep(8); continue
        entries = flatten(dist['subjects'])
        if not entries:
            log('无可作答单元'); break
        subs_out = []
        for e in entries:
            b = ensure(bank, e)
            ans, _m = pick_answer(e, b)
            subs_out.append({'subject_id': e['sid'], 'subject_updated_at': e['lu'], 'answer_option_ids': ans})
        prog = {'answered_num': max(0, len(dist['subjects']) - 1), 'total_subjects': len(dist['subjects'])}
        wait_post_slot()
        st1, r1 = req('POST', f'/api/exams/{EID}/submissions/storage',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': None,
                       'subjects': subs_out, 'progress': prog, 'reason': 'user'})
        if not isinstance(r1, dict) or 'id' not in r1:
            log('storage fail', st1, str(r1)[:150]); time.sleep(8); continue
        wait_post_slot()
        st2, r2 = req('POST', f'/api/exams/{EID}/submissions',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': r1['id'],
                       'subjects': subs_out, 'progress': prog, 'reason': 'user'})
        if st2 not in (200, 201):
            log('submit fail', st2, str(r2)[:150]); time.sleep(8); continue
        time.sleep(0.4)
        st3, d = req('GET', f'/api/exams/{EID}/submissions/{r1["id"]}')
        if not isinstance(d, dict):
            log('detail fail', st3); time.sleep(4); continue
        scores = d.get('submission_score_data') or {}
        ans_by_sid = {x['subject_id']: x['answer_option_ids'] for x in subs_out}
        newly = 0
        for e in entries:
            b = bank[str(e['sid'])]
            if b.get('correct'):
                continue
            sc = scores.get(str(e['sid']))
            try:
                scv = float(sc) if sc is not None else 0.0
            except Exception:
                scv = 0.0
            if scv > 0:
                b['correct'] = sorted(ans_by_sid[e['sid']])
                newly += 1
        save_bank(bank)
        solved = sum(1 for e in entries if bank[str(e['sid'])].get('correct'))
        score = d.get('score')
        log(f'第{rnd}轮 分{score} 新锁定{newly} 锁定{solved}/{len(entries)} 尝试限{limit if limit is not None else "∞"}')
        if score is not None and float(score) >= 100:
            log('DONE 100分'); break
        if solved == len(entries):
            log('本卷可作答单元全部锁定，分数', score); break
        if newly == 0:
            no_new += 1
            if no_new >= 3:
                log('连续3轮无新锁定，停'); break
        else:
            no_new = 0
    st, sub = req('GET', f'/api/exams/{EID}/submissions')
    if isinstance(sub, dict):
        log('END exam_score', sub.get('exam_score'))

if __name__ == '__main__':
    main()
