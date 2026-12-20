#!/usr/bin/env python3
# 全量视频覆盖补齐：对所有 completeness 视频探测服务端已覆盖区间，补齐缺口到 100%
# 用法: python3 fix_video_coverage.py <cookie_file> <state.json> [cid,cid,...]
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import fcntl, json, random, sys, time, urllib.error, urllib.request

CK = open(sys.argv[1]).read().strip()
STATE_FILE = sys.argv[2]
ONLY = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else None
B = 'https://lms.ouchn.cn'
COURSES = [1251907, 1250955, 1251787, 1251340, 1251749, 1251490, 1251569, 1250730, 1243434, 1250837]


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


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def get(path, tries=4):
    for i in range(tries):
        try:
            r = urllib.request.Request(B + path, headers={'cookie': CK})
            return json.loads(urllib.request.urlopen(r, timeout=30).read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(12 + 8 * i); continue
            time.sleep(2)
        except Exception:
            time.sleep(2)
    return None


def post(aid, cid, start, end, dur):
    h = {'cookie': CK, 'content-type': 'application/json', 'origin': B, 'referer': f'{B}/course/{cid}/ng'}
    body = json.dumps({'start': round(start, 2), 'end': round(end, 2), 'duration': round(dur, 2)}).encode()
    for i in range(4):
        try:
            r = urllib.request.Request(f'{B}/api/course/activities-read/{aid}', data=body, method='POST', headers=h)
            resp = urllib.request.urlopen(r, timeout=25)
            j = json.loads(resp.read().decode())
            return resp.status in (200, 201), j
        except urllib.error.HTTPError as e:
            if e.code in (418, 429, 503):
                time.sleep(15 + 10 * i); continue
            return False, None
        except Exception:
            time.sleep(1.5)
    return False, None


def merge(ranges, dur):
    rs = sorted((max(0.0, float(a)), min(dur, float(b))) for a, b in (ranges or []))
    out = []
    for a, b in rs:
        if out and a <= out[-1][1] + 0.05:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def gaps(ranges, dur):
    m = merge(ranges, dur)
    gs = []
    cur = 0.0
    for a, b in m:
        if a > cur + 0.05:
            gs.append((cur, a))
        cur = max(cur, b)
    if cur < dur - 0.05:
        gs.append((cur, dur))
    return gs


def main():
    st = json.load(open(STATE_FILE))
    posts = 0
    for cid in (ONLY or COURSES):
        acts = get(f'/api/course/{cid}/all-activities?activity_types=learning_activities,exams,classrooms')
        if not acts:
            log('course', cid, 'fetch fail'); continue
        vids = []
        for a in acts.get('learning_activities', []):
            if a.get('type') != 'online_video' or a.get('completion_criterion_key') != 'completeness':
                continue
            dur = 0.0
            for u in (a.get('uploads') or []):
                for v in (u.get('videos') or []):
                    dur = max(dur, float(v.get('duration') or 0))
                if u.get('audio'):
                    dur = max(dur, float(u['audio'].get('duration') or 0))
            if dur > 0:
                vids.append((a['id'], dur, (a.get('title') or '')[:16]))
        need = 0
        for idx, (aid, dur, title) in enumerate(vids, 1):
            wait_post_slot()
            ok, j = post(aid, cid, dur - 1, dur, dur)
            posts += 1
            if not ok or not isinstance(j, dict):
                log('  probe fail', aid); continue
            dd = j.get('data') if isinstance(j.get('data'), dict) else j
            comp = float(dd.get('completeness') or 0)
            if comp >= 100:
                st[str(aid)] = {'covered': dur, 'cid': cid, 'dur': dur, 'at': time.time()}
                continue
            gs = gaps(dd.get('ranges'), dur)
            log(f'  {cid} {idx}/{len(vids)} aid={aid} {title} comp={comp} gaps={[(round(a), round(b)) for a, b in gs]}')
            for a, b in gs:
                cur = a
                while cur < b - 0.01:
                    nxt = min(cur + 100.0, b)
                    wait_post_slot()
                    ok2, j2 = post(aid, cid, cur, nxt, dur)
                    posts += 1
                    if not ok2:
                        log('    post fail', aid, round(cur), round(nxt)); break
                    cur = nxt
                    st[str(aid)] = {'covered': min(cur, dur), 'cid': cid, 'dur': dur, 'at': time.time()}
                    json.dump(st, open(STATE_FILE, 'w'))
            need += 1
            if idx % 10 == 0:
                log(f'  {cid} progress {idx}/{len(vids)} posts={posts}')
        json.dump(st, open(STATE_FILE, 'w'))
        cr = get(f'/api/course/{cid}/my-completeness') or {}
        log(f'course {cid} 修正{need}个视频 posts={posts} pct={cr.get("study_completeness")}')
    log('ALL DONE fix_video_coverage posts=', posts)


if __name__ == '__main__':
    main()
