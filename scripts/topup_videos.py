#!/usr/bin/env python3
# 把 state 中未覆盖到 100% 时长的视频补齐（86% 阈值能完成活动，但学习进度按覆盖比例计）
# 用法: python3 topup_videos.py <cookie_file> <state.json>
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, math, random, sys, time, urllib.error, urllib.request

CK = open(sys.argv[1]).read().strip()
STATE_FILE = sys.argv[2]
B = 'https://lms.ouchn.cn'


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


def post(aid, cid, start, end, dur):
    h = {'cookie': CK, 'content-type': 'application/json', 'origin': B,
         'referer': f'{B}/course/{cid}/ng'}
    body = json.dumps({'start': round(start, 2), 'end': round(end, 2), 'duration': round(dur, 2)}).encode()
    for i in range(4):
        try:
            r = urllib.request.Request(f'{B}/api/course/activities-read/{aid}', data=body, method='POST', headers=h)
            resp = urllib.request.urlopen(r, timeout=25)
            j = json.loads(resp.read().decode())
            return resp.status in (200, 201), j
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(15 + 10 * i)
                continue
            return False, None
        except Exception:
            time.sleep(1)
    return False, None


def main():
    st = json.load(open(STATE_FILE))
    todo = [(aid, v) for aid, v in st.items() if v['covered'] < v['dur'] - 0.01]
    print('topup videos', len(todo), flush=True)
    done_posts = 0
    for idx, (aid, v) in enumerate(todo, 1):
        aid_i = int(aid)
        cid = v['cid']
        dur = float(v['dur'])
        covered = float(v['covered'])
        while covered < dur - 0.01:
            nxt = min(covered + 100, dur)
            wait_post_slot()
            ok, j = post(aid_i, cid, covered, nxt, dur)
            done_posts += 1
            if not ok:
                print('  fail', aid, covered, nxt, flush=True)
                break
            covered = nxt
            v['covered'] = covered
            st[aid] = v
            json.dump(st, open(STATE_FILE, 'w'))
        if idx % 10 == 0 or idx == len(todo):
            print(f'  {idx}/{len(todo)} posts={done_posts}', flush=True)
    print('topup done', flush=True)


if __name__ == '__main__':
    main()
