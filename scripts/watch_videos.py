#!/usr/bin/env python3
# 国开学习网：真正把「需累积观看 80%」的视频刷成已完成
# 平台规则（实测）：
#   - 只有 completion_criterion_key == 'completeness'（需累积观看80%）的视频才计入完成度
#   - 上报区间必须分块，单块过大（>约时长一半或 >200s）会被平台丢弃 → 每块取 min(0.45*时长, 180)
#   - 分块之间不需要等真实时长，快速连发即可
# 用法: python3 watch_videos.py <cookie_file> <label>
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import json, os, random, sys, time, urllib.request, urllib.error, fcntl

CKFILE, LABEL = sys.argv[1], sys.argv[2]
CK = open(CKFILE).read().strip()
B = 'https://lms.ouchn.cn'
LOG = f'/tmp/ouchn_watch_{LABEL}.log'
STATE = f'/tmp/ouchn_watch_{LABEL}_state.json'
STATS = f'/tmp/ouchn_watch_{LABEL}_stats.json'
COURSES = [1251907, 1250955, 1251787, 1251340, 1251490, 1251749,
           1251569, 1250730, 1243434, 1250837]
TARGET_RATIO = 0.86          # 观看到的比例（>80% 判定完成）
CHUNK_RATIO = 0.5            # 单块占时长比例（实测 51% 可接受）
CHUNK_MAX = 100              # 单块绝对上限（秒，实测 100s 可接受）
ROUND = 0.85

_RATE_FILE = '/tmp/ouchn_global_rate.txt'
_RATE_LOCK = '/tmp/ouchn_global_rate.lock'


def wait_post_slot(gap=None):
    """与刷题/补活动共用的全局 POST 限速，防止 WAF 418
    只在锁内预约下一个时间槽，睡眠放在锁外，避免多进程排队时被饿死"""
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
    line = time.strftime('%H:%M:%S') + ' ' + ' '.join(str(x) for x in a)
    print(line, flush=True)
    try:
        with open(LOG, 'a') as f:
            f.write(line + '\n')
    except Exception:
        pass


def get(path, tries=5):
    for i in range(tries):
        try:
            r = urllib.request.Request(B + path, headers={'cookie': CK})
            return json.loads(urllib.request.urlopen(r, timeout=25).read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(15 + 8 * i)
                continue
            time.sleep(1.5)
        except Exception:
            time.sleep(1.5)
    return None


def post(aid, cid, start, end, dur):
    h = {'cookie': CK, 'content-type': 'application/json', 'origin': B,
         'referer': f'{B}/course/{cid}/ng'}
    body = json.dumps({'start': round(start, 2), 'end': round(end, 2), 'duration': round(dur, 2)}).encode()
    for i in range(4):
        try:
            wait_post_slot()
            r = urllib.request.Request(f'{B}/api/course/activities-read/{aid}',
                                       data=body, method='POST', headers=h)
            urllib.request.urlopen(r, timeout=20).read()
            return True
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                log('  限流', e.code, '退避', 20 + 10 * i)
                time.sleep(20 + 10 * i)
                continue
            return False
        except Exception:
            time.sleep(2)
    return False


def scan():
    """返回待刷视频列表（官方未完成 + 需要累积观看的视频）"""
    out = []
    for cid in COURSES:
        cr = get(f'/api/course/{cid}/my-completeness')
        if not cr:
            continue
        comp = set((cr.get('completed_result', {}).get('completed', {}) or {}).get('learning_activity', []))
        acts = get(f'/api/course/{cid}/all-activities?activity_types=learning_activities,exams,classrooms')
        if not acts:
            continue
        for a in acts.get('learning_activities', []):
            if a.get('type') != 'online_video':
                continue
            if a.get('completion_criterion_key') != 'completeness':
                continue
            if a['id'] in comp:
                continue
            dur = 0.0
            for u in (a.get('uploads') or []):
                for v in (u.get('videos') or []):
                    dur = max(dur, float(v.get('duration') or 0))
                if u.get('audio'):
                    dur = max(dur, float(u['audio'].get('duration') or 0))
            if dur <= 0:
                continue
            out.append({'cid': cid, 'aid': a['id'], 'dur': dur, 'title': (a.get('title') or '')[:22]})
    return out


def write_stats(d):
    try:
        json.dump(d, open(STATS, 'w'), ensure_ascii=False)
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def save_state(st):
    try:
        json.dump(st, open(STATE, 'w'), ensure_ascii=False)
    except Exception:
        pass


def posts_needed(vid, state):
    dur = vid['dur']
    chunk = max(20.0, min(dur * CHUNK_RATIO, CHUNK_MAX))
    target = dur * TARGET_RATIO
    prev = float(state.get(str(vid['aid']), {}).get('covered', 0) or 0)
    return max(0, int((target - prev) // chunk) + (1 if (target - prev) % chunk else 0))


def handle(vid, state):
    aid, cid, dur = vid['aid'], vid['cid'], vid['dur']
    chunk = max(20.0, min(dur * CHUNK_RATIO, CHUNK_MAX))
    target = dur * TARGET_RATIO
    prev = float(state.get(str(aid), {}).get('covered', 0) or 0)
    sent = 0
    if prev >= target:
        return 0
    if prev <= 0:
        prev = 0.0
    while prev < target:
        nxt = min(prev + chunk, dur)
        ok = post(aid, cid, prev, nxt, dur)
        if not ok:
            log('  POST失败', aid, '重试小块')
            chunk = max(10.0, chunk * 0.5)
            time.sleep(3)
            continue
        prev = nxt
        sent += 1
        state[str(aid)] = {'covered': prev, 'cid': cid, 'dur': dur, 'at': time.time()}
        save_state(state)
        time.sleep(0.6)
    return sent


def main():
    log('=== watch_videos start', LABEL)
    state = load_state()
    for round_no in range(6):
        pend = scan()
        if not pend:
            log('ALL DONE 无待刷视频')
            break
        log(f'第{round_no + 1}轮 待刷视频', len(pend))
        posts_left = sum(posts_needed(v, state) for v in pend)
        for idx, v in enumerate(pend, 1):
            sent = handle(v, state)
            posts_left = max(0, posts_left - sent)
            write_stats({'done': len(state), 'remain': len(pend), 'posts_left': posts_left,
                         'ts': time.time(), 'label': LABEL})
            if idx % 3 == 0 or idx == len(pend):
                log(f'  进度 {idx}/{len(pend)} 剩请求{posts_left} 最近:{v["title"]}')
        log(f'第{round_no + 1}轮结束，本地记录', len(state))
    # 校验
    still = scan()
    if still:
        log('WARN 仍有未确认视频', len(still))
        for v in still[:10]:
            log('   缺', v['aid'], v['title'])
    else:
        log('ALL DONE 已核验')


if __name__ == '__main__':
    main()
