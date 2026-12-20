#!/usr/bin/env python3
"""纯 HTTP 登录国开学习网（不开浏览器，省内存）
用法: python3 login_http.py <学号> <密码> <cookie输出文件>
流程: GET lms 触发 IAM 登录页 → POST /am/oauth2/doLogin → 跟随 redirect 完成 SSO → 导出 ouchn.cn cookie
"""
import os as _os
for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
    _os.environ.pop(_k, None)

import http.cookiejar, json, sys, urllib.parse, urllib.request

USER, PWD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
IAM = 'https://iam.pt.ouchn.cn'
CLIENT_ID = 'f1169feacbf64a1e'

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
op.addheaders = [('User-Agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36')]

# 1. 触发 IAM 登录页，拿会话 cookie
r = op.open('https://lms.ouchn.cn/user/courses', timeout=30)
html = r.read().decode('utf-8', 'ignore')
if 'doLogin' not in html:
    print('未进入登录页', r.geturl()); sys.exit(1)

# 2. 提交账号密码
body = urllib.parse.urlencode({'name': USER, 'pwd': PWD, 'client_id': CLIENT_ID}).encode()
req = urllib.request.Request(IAM + '/am/oauth2/doLogin', data=body, headers={
    'X-Requested-With': 'XMLHttpRequest', 'Origin': IAM,
    'Referer': IAM + '/am/oauth2/authorize?service=initService',
    'Content-Type': 'application/x-www-form-urlencoded',
})
res = json.loads(op.open(req, timeout=30).read().decode())
if res.get('type') != 'redirect':
    print('登录失败', res); sys.exit(1)

# 3. 跟随 redirect 完成 SSO
r2 = op.open(res['url'], timeout=40)
r2.read()
print('SSO 完成 ->', r2.geturl())

# 4. 导出 ouchn.cn 域 cookie
parts = [f'{c.name}={c.value}' for c in cj if 'ouchn.cn' in c.domain]
ck = '; '.join(parts)
open(OUT, 'w').write(ck)
names = [c.name for c in cj if 'lms.ouchn.cn' in c.domain]
print('cookie bytes', len(ck), 'lms cookies', names)

# 5. 校验
req = urllib.request.Request('https://lms.ouchn.cn/api/my-courses?fields=id', headers={'cookie': ck})
data = urllib.request.urlopen(req, timeout=25).read().decode()
print('校验', data.strip()[:80])
