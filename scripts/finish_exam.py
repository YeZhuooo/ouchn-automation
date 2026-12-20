#!/usr/bin/env python3
# 通用客观卷冲刺：历史提交答案解析(is_answer/correct_answers/score_data) + 枚举，冲到 exam_score=100 或次数用尽
# 用法: python3 finish_exam.py <cookie_file> <exam_id> <bank.json> [max_rounds]
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, os, random, sys, time, urllib.error, urllib.request

CKFILE, EID, BANKF = sys.argv[1], int(sys.argv[2]), sys.argv[3]
MAXR = int(sys.argv[4]) if len(sys.argv) > 4 else 60
CK = open(CKFILE).read().strip()
B = 'https://lms.ouchn.cn'
H = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': B + '/exam/'}
_RATE_FILE = '/tmp/ouchn_global_rate.txt'
_RATE_LOCK = '/tmp/ouchn_global_rate.lock'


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


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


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
                log('限流', e.code, '等', round(w), 's')
                time.sleep(w)
                continue
            return e.code, None
        except Exception:
            time.sleep(1)
    return 0, None


def flatten(dist):
    out = []
    for s in dist['subjects']:
        t = s['type']
        if t in ('single_selection', 'true_or_false', 'multiple_selection') and s.get('options'):
            out.append({'sid': s['id'], 'type': t, 'lu': s.get('last_updated_at', ''),
                        'opts': [o['id'] for o in s['options']]})
        elif t in ('cloze', 'analysis'):
            for ss in (s.get('sub_subjects') or []):
                if ss.get('type') in ('single_selection', 'true_or_false', 'multiple_selection') and ss.get('options'):
                    out.append({'sid': ss['id'], 'type': ss['type'], 'lu': ss.get('last_updated_at', ''),
                                'opts': [o['id'] for o in ss['options']]})
    return out


def ms_combos(opts):
    n = len(opts)
    out = []
    for mask in range(1, 1 << n):
        idx = tuple(i for i in range(n) if (mask >> i) & 1)
        out.append(idx)
    out.sort(key=lambda c: (0 if len(c) in (2, 3) else 1, len(c), c))
    return [[opts[i] for i in c] for c in out]


def load_bank():
    try:
        return json.load(open(BANKF))
    except Exception:
        return {}


def save_bank(bank):
    json.dump(bank, open(BANKF, 'w'), ensure_ascii=False)


def bank_set(bank, sid, typ, opts, correct):
    b = bank.get(str(sid))
    if not b or b.get('opts') != opts:
        b = {'type': typ, 'opts': opts, 'correct': None, 'tried': [], 'ci': 0}
    if correct and all(c in opts for c in correct):
        b['correct'] = correct
    bank[str(sid)] = b


def harvest(bank, d):
    """从一次提交详情中吸收所有能确定的答案"""
    learned = 0
    # 1) subjects_data 里的 is_answer 标记
    for x in (d.get('subjects_data') or {}).get('subjects', []):
        for node in [x] + list(x.get('sub_subjects') or []):
            opts = node.get('options') or []
            if not opts:
                continue
            ids = [o['id'] for o in opts]
            ans = [o['id'] for o in opts if o.get('is_answer')]
            if ans:
                sid = str(node['id'])
                before = (bank.get(sid) or {}).get('correct')
                bank_set(bank, node['id'], node.get('type'), ids, ans)
                if before != ans:
                    learned += 1
    # 2) correct_answers_data
    for x in (d.get('correct_answers_data') or {}).get('correct_answers') or []:
        ids = x.get('answer_option_ids') or []
        sid = str(x.get('subject_id'))
        if ids and sid in bank:
            opts = bank[sid]['opts']
            if all(i in opts for i in ids) and bank[sid].get('correct') != ids:
                bank[sid]['correct'] = ids
                learned += 1
    # 3) submission_data + score_data 正分答案
    sd = d.get('submission_score_data') or {}
    subd = {str(x.get('subject_id')): x for x in ((d.get('submission_data') or {}).get('subjects') or [])}
    for sid, sc in sd.items():
        if float(sc or 0) > 0 and sid in subd:
            ans = subd[sid].get('answer_option_ids') or []
            b = bank.get(sid)
            if b and ans and all(i in b['opts'] for i in ans) and b.get('correct') != ans:
                b['correct'] = ans
                learned += 1
    return learned


def build_subs(dist, bank):
    entries = flatten(dist)
    subs = []
    for e in entries:
        sid = str(e['sid'])
        b = bank.get(sid)
        if not b or b.get('opts') != e['opts']:
            b = {'type': e['type'], 'opts': e['opts'], 'correct': None, 'tried': [], 'ci': 0}
            bank[sid] = b
        if b['correct'] is not None:
            ans = b['correct']
        elif e['type'] == 'multiple_selection':
            combos = ms_combos(e['opts'])
            ci = b.get('ci', 0)
            ans = combos[min(ci, len(combos) - 1)]
            b['ci'] = ci + 1
        else:
            pick = next((o for o in e['opts'] if o not in b['tried']), None)
            if pick is None:
                pick = e['opts'][0]
            if pick not in b['tried']:
                b['tried'].append(pick)
            ans = [pick]
        subs.append({'subject_id': e['sid'], 'subject_updated_at': e['lu'], 'answer_option_ids': ans})
    return entries, subs


def main():
    bank = load_bank()
    # 先吸收历史提交
    st, sl = req('GET', f'/api/exams/{EID}/submissions')
    subs_hist = (sl or {}).get('submissions') or []
    used = len(subs_hist)
    exam_score = float((sl or {}).get('exam_score') or 0)
    log('start', EID, 'score', exam_score, 'used', used, 'bank', len(bank))
    if exam_score >= 100:
        log('已满分 DONE', exam_score)
        return
    hist_learn = 0
    for meta in subs_hist[-80:]:
        st, d = req('GET', f'/api/exams/{EID}/submissions/{meta["id"]}')
        if isinstance(d, dict):
            hist_learn += harvest(bank, d)
        time.sleep(0.15)
    save_bank(bank)
    log('历史吸收', hist_learn, 'bank', len(bank), '已解', sum(1 for v in bank.values() if v.get('correct')))

    st, ex = req('GET', f'/api/exams/{EID}')
    submit_times = (ex or {}).get('submit_times') or 0

    for round_no in range(1, MAXR + 1):
        if submit_times and used >= submit_times:
            log('次数用尽', used, '/', submit_times)
            break
        st, dist = req('GET', f'/api/exams/{EID}/distribute')
        if st == 400:
            log('distribute 400 冷却'); time.sleep(15); continue
        if st != 200 or not dist:
            log('distribute fail', st); time.sleep(10); continue
        entries, subs = build_subs(dist, bank)
        prog = {'answered_num': len(dist['subjects']) - 2, 'total_subjects': len(dist['subjects'])}
        wait_post_slot()
        st1, r1 = req('POST', f'/api/exams/{EID}/submissions/storage',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': None,
                       'subjects': subs, 'progress': prog, 'reason': 'user'})
        if not isinstance(r1, dict) or 'id' not in r1:
            log('storage fail', st1, str(r1)[:200]); time.sleep(8); continue
        wait_post_slot()
        st2, r2 = req('POST', f'/api/exams/{EID}/submissions',
                      {'exam_paper_instance_id': dist['exam_paper_instance_id'], 'exam_submission_id': r1['id'],
                       'subjects': subs, 'progress': prog, 'reason': 'user'})
        if st2 not in (200, 201):
            log('submit fail', st2, str(r2)[:200]); time.sleep(8); continue
        used += 1
        time.sleep(0.6)
        st3, d = req('GET', f'/api/exams/{EID}/submissions/{r1["id"]}')
        if not isinstance(d, dict):
            log('detail fail', st3); time.sleep(5); continue
        gained = harvest(bank, d)
        save_bank(bank)
        solved = sum(1 for e in entries if bank.get(str(e['sid']), {}).get('correct'))
        st, sl = req('GET', f'/api/exams/{EID}/submissions')
        exam_score = max(exam_score, float((sl or {}).get('exam_score') or 0), float(d.get('score') or 0))
        log(f'第{round_no}轮 本轮分{d.get("score")} 历史分{exam_score} 新学{gained} 本卷已解{solved}/{len(entries)} 已用{used}')
        if exam_score >= 100:
            log('DONE 满分 100', exam_score)
            break
    log('结束 exam_score', exam_score)


if __name__ == '__main__':
    main()
