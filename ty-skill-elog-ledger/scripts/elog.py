#!/usr/bin/env python3
"""e日志台账接口客户端。示例：elog.py list tasks --where owner=周维。仅依赖标准库。"""
import argparse
import getpass
import json
import os
import re
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = 'https://scfdata.tygps.com/tyi/elog-ledger'
CONFIG = Path.home() / '.config/ty-elog-ledger/client.json'
READ_POSTS = {'/api/zentao/preflight', '/api/zentao/backfill/preview',
              '/api/zentao/reconcile/preview', '/api/data/import/preview',
              '/api/mylog-map/import/preview'}
TABLES = ('requirements', 'bugs', 'tasks', 'versions', 'modules', 'staff')


class ClientError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 网关跳转不携带身份跟随，避免会话发到其它域名或错误的入口。
        return None


def load_config():
    if CONFIG.exists():
        config = json.loads(CONFIG.read_text(encoding='utf-8'))
        if not isinstance(config, dict):
            raise ClientError('本地配置必须是 JSON 对象')
        return config
    return {}


def save_config(config):
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # 只在交互登录/配置时写凭据，0600 在创建时生效；例如 session 不进入命令行参数。
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        json.dump(config, out, ensure_ascii=False, indent=2)


def base_url(value):
    p = urllib.parse.urlsplit(value)
    local = p.hostname in ('127.0.0.1', 'localhost', '::1')
    if not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ClientError('服务地址必须是不含凭据、查询串和片段的 URL')
    if p.scheme != 'https' and not (p.scheme == 'http' and local):
        raise ClientError('远程服务必须使用 HTTPS；HTTP 仅支持本机回环地址')
    return value.rstrip('/')


def clean(value, secrets=()):
    if isinstance(value, dict):
        return {k: ('[已隐藏]' if k.lower() in ('session', 'token', 'password', 'access_token')
                    else clean(v, secrets)) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, '[已隐藏]')
    return value


class Client:
    def __init__(self, config, url=None, timeout=120):
        self.url = base_url(url or os.getenv('ELOG_LEDGER_URL') or config.get('base_url') or DEFAULT_URL)
        session, token = os.getenv('ELOG_LEDGER_SESSION'), os.getenv('ELOG_LEDGER_AGENT_TOKEN')
        if session and token:
            raise ClientError('同时提供了两种环境凭据，请只指定一个操作身份')
        # 环境身份整体覆盖文件身份，避免 Agent 操作误用已保存的个人会话。
        self.session = session or ('' if token else config.get('session', ''))
        self.token = token or ('' if session else config.get('agent_token', ''))
        self.timeout = timeout

    def request(self, method, route, body=None, apply=False, dry_run=False):
        # 保留网关前缀。例如 base=/tyi/elog-ledger，route=/api/tasks，不能用 urljoin 丢掉前缀。
        path = urllib.parse.urlsplit(route)
        decoded = urllib.parse.unquote(path.path)
        if (path.scheme or path.netloc or path.fragment or not (decoded.startswith('/api/') or (method == 'GET' and decoded == '/data/zentao-map.json'))
                or '\\' in decoded or any(x in ('.', '..') for x in decoded.split('/'))
                or any(ord(x) < 32 for x in route)):
            raise ClientError('仅接受 /api/ 路径或只读禅道映射路径，禁止跳转和目录穿越')
        mutates = method != 'GET' and not (method == 'POST' and path.path in READ_POSTS)
        if method == 'GET' and body is not None:
            raise ClientError('GET 不接受 JSON 请求体，请使用 URL 查询参数')
        if mutates and not apply and not dry_run:
            raise ClientError('写操作需 --apply；先检查目标与数据，或用 --dry-run 预览')
        if dry_run:
            return {'dry_run': True, 'method': method, 'url': self.url + route,
                    'body': clean(body), 'mutates': mutates}
        if mutates and not (self.session or self.token) and not route.startswith('/api/auth/'):
            raise ClientError('写操作缺少会话或 Agent 令牌，请先 configure 或 login')
        headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
        if self.session:
            headers['X-Elog-Session'] = self.session
        elif self.token:
            headers['X-Agent-Token'] = self.token
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(self.url + route, data=data, headers=headers, method=method)
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            # 仅保留限长、脱敏的 JSON 业务诊断；HTML/原始异常不进入输出。
            hints = {401: '会话过期或未登录', 403: '身份无此权限', 404: '接口或记录不存在',
                     409: '记录冲突，先查询当前状态', 400: '请求字段或业务校验未通过'}
            detail = {}
            try:
                error = json.loads(exc.read(65536))
                if isinstance(error, dict):
                    detail = {k: error[k] for k in ('code', 'error', 'plan', 'mapping') if k in error}
            except (ValueError, UnicodeError):
                pass
            finally:
                exc.close()
            secrets = [self.session, self.token]
            if isinstance(body, dict):
                secrets += [str(body.get(k, '')) for k in ('password', 'token', 'session')]
            diagnostic = json.dumps(clean(detail, secrets), ensure_ascii=False) if detail else ''
            diagnostic = re.sub(r'(?i)Bearer\s+[A-Za-z0-9._~+/-]+', 'Bearer [已隐藏]', diagnostic)[:4000]
            raise ClientError(f'HTTP {exc.code}：{hints.get(exc.code, "服务请求失败")}；{diagnostic}；写请求结果需查询核对，勿盲目重试') from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ClientError('连接失败或超时；写入结果未知，先查询目标与修改日志再决定是否重试') from None
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ClientError('接口返回非 JSON；检查服务地址及网关前缀，写入结果需核对') from None
        if isinstance(result, dict) and (result.get('ok') is False or result.get('error')):
            # 返回结构仍交由调用方区分批量部分成功；顶层失败不冒充成功。
            if route != '/api/auth/me':
                raise ClientError('接口返回业务失败；请核对权限、请求字段和目标记录')
        return result


def collect_modules(value):
    """递归取出请求体里所有 module 字段的非空取值。"""
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k == 'module' and isinstance(v, str) and v.strip():
                found.append(v.strip())
            else:
                found.extend(collect_modules(v))
    elif isinstance(value, list):
        for v in value:
            found.extend(collect_modules(v))
    return found


def validate_modules(client, body):
    """module 只能取 /api/modules 字典里的名称，不许自造。"""
    requested = sorted(set(collect_modules(body)))
    if not requested:
        return
    rows = client.request('GET', '/api/modules')
    if isinstance(rows, dict):
        rows = rows.get('items') or []
    names = {r.get('name') for r in rows if isinstance(r, dict) and r.get('name')}
    if not names:
        raise ClientError('无法读取模块字典，拒绝写入自定义 module；先确认 /api/modules 可用')
    unknown = [m for m in requested if m not in names]
    if unknown:
        raise ClientError('module 必须是台账模块字典中的名称，不允许自造：' + '、'.join(unknown)
                          + '；可选：' + '、'.join(sorted(names)))


def filter_rows(rows, where, contains, item_id):
    pairs = []
    for term in where:
        if '=' not in term:
            raise ClientError('--where 格式应为 字段=值，例如 owner=周维')
        pairs.append(term.split('=', 1))
    return [r for r in rows if isinstance(r, dict)
            and (not item_id or str(r.get('taskId') or r.get('id') or r.get('perId')) == item_id)
            and all(str(r.get(k, '')) == v for k, v in pairs)
            and (not contains or contains.casefold() in json.dumps(r, ensure_ascii=False).casefold())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', help='覆盖配置中的服务地址，保留网关前缀')
    parser.add_argument('--timeout', type=float, default=120)
    sub = parser.add_subparsers(dest='command', required=True)
    setup = sub.add_parser('configure', help='交互保存地址及可选 Agent 令牌/已有网页登录会话')
    setup.add_argument('--auth', choices=('agent', 'session'))
    sub.add_parser('login', help='交互账号密码登录，不在命令行传密码')
    listing = sub.add_parser('list', help='读取实时集合并在本地筛选；不使用服务端不存在的查询参数')
    listing.add_argument('table', choices=TABLES)
    listing.add_argument('--where', action='append', default=[])
    listing.add_argument('--contains', default='')
    listing.add_argument('--id')
    listing.add_argument('--limit', type=int, default=50)
    req = sub.add_parser('request', help='直接请求已核实的台账接口')
    req.add_argument('method', choices=('GET', 'POST', 'PUT', 'DELETE', 'PATCH'))
    req.add_argument('route')
    req.add_argument('--json-file', help='UTF-8 JSON 文件；- 表示从标准输入读取')
    req.add_argument('--apply', action='store_true')
    req.add_argument('--plan-confirmed', action='store_true',
                     help='已向用户展示最终完整写入方案并获明确确认；--apply 写入台账时必填')
    req.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    config = load_config()
    if args.command == 'configure':
        url = base_url(args.base_url or input('台账服务地址: ').strip())
        # 凭据绑定服务地址；切换服务不沿用旧凭据。例如测试环境不能复用生产会话。
        config = {'base_url': url}
        if args.auth:
            secret = getpass.getpass('Agent 令牌: ' if args.auth == 'agent' else '网页登录会话: ')
            if not secret.strip():
                raise ClientError('凭据不能为空')
            config['agent_token' if args.auth == 'agent' else 'session'] = secret.strip()
        save_config(config)
        print(json.dumps({'ok': True, 'base_url': url, 'config': str(CONFIG)}, ensure_ascii=False))
        return
    # 地址覆盖时不把配置文件中另一台服务的凭据发过去；环境变量由调用者显式绑定。
    selected = args.base_url or os.getenv('ELOG_LEDGER_URL')
    if selected and base_url(selected) != base_url(config.get('base_url', DEFAULT_URL)):
        config = {'base_url': selected}
    client = Client(config, args.base_url, args.timeout)
    if args.command == 'login':
        username = input('账号: ').strip()
        password = getpass.getpass('密码: ')
        result = client.request('POST', '/api/auth/password', {'username': username, 'password': password}, apply=True)
        if not result.get('session'):
            raise ClientError('登录未返回会话')
        save_config({'base_url': client.url, 'session': result['session']})
        result = {'ok': True, 'user': result.get('user'), 'session_saved': True}
    elif args.command == 'list':
        if args.limit < 1:
            raise ClientError('--limit 必须大于零')
        # 新字典有外层对象，例如 {"staff":[{"name":"示例","perId":"123"}]}，四张业务表仍直接返回数组。
        route = '/api/mylog/staff-list' if args.table == 'staff' else '/api/' + args.table
        rows = client.request('GET', route)
        if isinstance(rows, dict) and args.table in ('modules', 'staff'):
            rows = rows.get('items' if args.table == 'modules' else 'staff')
        if not isinstance(rows, list):
            raise ClientError('集合接口未返回数组')
        matches = filter_rows(rows, args.where, args.contains, args.id)
        result = {'count': len(matches), 'returned': min(len(matches), args.limit), 'items': matches[:args.limit]}
    else:
        body = None
        if args.json_file:
            text = sys.stdin.read() if args.json_file == '-' else Path(args.json_file).read_text(encoding='utf-8')
            body = json.loads(text)
        if args.apply and not args.dry_run and not args.plan_confirmed:
            raise ClientError('写入台账前必须先把最终完整方案（父条目、描述原文、负责人、端、类型、计划起止、工时、状态/改动字段）'
                              '列给用户并获其明确确认；未确认不得写入，确认后加 --plan-confirmed 再执行 --apply')
        if args.apply and not args.dry_run and args.method != 'GET' and body is not None:
            validate_modules(client, body)
        result = client.request(args.method, args.route, body, args.apply, args.dry_run)
    print(json.dumps(clean(result, (client.session, client.token)), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ClientError, ValueError, OSError, EOFError) as exc:
        # 已知错误只输出安全提示；配置/文件解析异常不带可能包含秘密的原文。
        message = str(exc) if isinstance(exc, ClientError) else '本地配置或 JSON 输入无效，请检查文件和格式'
        print(json.dumps({'ok': False, 'error': message}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
