"""交大基础查询：固定官方接口、本机加密缓存、不创建浏览器窗口。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
import secrets
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from .campus_sso import CampusSSOService
from .jaccount import API_ORIGIN, AUTHORIZE_URL, JAccountError, JAccountService, redirect_parts

CAPABILITIES = ('status', 'profile', 'positions', 'rights', 'organizations', 'calendar')
PERSONAL = {'profile', 'positions', 'rights'}
PATHS = {'profile': '/v1/me/profile', 'positions': '/v1/enterprise/user/positions',
         'rights': '/v1/enterprise/user/rights', 'organizations': '/v1/enterprise/organizes',
         'calendar': '/v1/enterprise/calendar'}
TTL = {'profile': 600, 'positions': 600, 'rights': 600, 'organizations': 86400, 'calendar': 3600}
FIELDS = {'profile': {'account', 'accountPhotoUrl', 'id', 'kind', 'name', 'timeZone', 'unionId'},
          'positions': {'account', 'name', 'positions'},
          'rights': {'code', 'name', 'description'},
          'organizations': {'organizeId', 'organizeName', 'tags', 'disabled', 'independent'},
          'calendar': {'day', 'type'}}
NESTED_FIELDS = {'post', 'dept', 'postCode', 'postName', 'formal', 'bizTypes',
                 'parentOrganizeId', 'independent', 'code', 'name', 'id', 'kind', 'userType', 'organize', 'topOrganize',
                 'organizeId', 'organizeName', 'expireDate', 'status', 'default', 'title', 'type'}


CALENDAR_TYPES = {1: '工作日', 2: '节假日', 3: '周末', 4: '寒假', 5: '暑假'}


def calendar_summary(items, params):
    start, end = date.fromisoformat(params['from']), date.fromisoformat(params['to'])
    ordered = sorted(items, key=lambda row: row['day'])
    known = {row['day']: row['type'] for row in ordered}
    periods = []
    # 寒暑假标记常只出现在周一至周五。只合并两端有同类标记且中间
    # 连续为节假日/周末的间隔；单独周末不能生成寒暑假，缺失日期不能跨越。
    for kind in (2, 4, 5):
        current = None
        for row in ordered:
            if row['type'] != kind:
                continue
            day = date.fromisoformat(row['day'])
            join = False
            if current:
                cursor = date.fromisoformat(current['to']) + timedelta(days=1)
                join = cursor == day
                if kind in (4, 5) and not join:
                    join = True
                    while cursor < day:
                        if known.get(cursor.isoformat()) not in (2, 3):
                            join = False
                            break
                        cursor += timedelta(days=1)
            if join:
                current['to'] = row['day']
                current['marked_days'] += 1
            else:
                current = {'from': row['day'], 'to': row['day'], 'type': kind,
                           'type_name': CALENDAR_TYPES[kind], 'marked_days': 1}
                periods.append(current)
    periods.sort(key=lambda period: (period['from'], period['type']))
    for period in periods:
        before = date.fromisoformat(period['from']) - timedelta(days=1)
        after = date.fromisoformat(period['to']) + timedelta(days=1)
        vacation = period['type'] in (4, 5)
        period.update(start_confirmed=known.get(before.isoformat()) == 1 if vacation else before.isoformat() in known,
                      end_confirmed=known.get(after.isoformat()) == 1 if vacation else after.isoformat() in known)
        if vacation:
            period['basis'] = '同类寒暑假标记间连续节假日/周末合并；段前段后的未标记周末不推定为学期放假。'
    expected = (end - start).days + 1
    return {'type_names': {str(kind): name for kind, name in CALENDAR_TYPES.items()},
            'holiday_periods': periods,
            'coverage': {'expected_days': expected, 'returned_days': len(known), 'complete': len(known) == expected},
            'summary_scope': 'entire_requested_range'}


def tool_definition():
    return {'name': 'campus_api_query', 'description':
        '优先用交大官方API查询本人基本资料、岗位身份、应用内权限、学校组织机构与校历。'
        '不打开网页；已有校园会话可自动完成本应用basic授权，凭据只在本机处理。'
        '结果标明来源、查询时间与缓存状态。calendar支持一年范围与holiday_periods寒暑假汇总，不是个人日程；'
        'rights不是OAuth权限。查不到或授权失败时说明具体状态，不自动改走浏览器。',
        'parameters': {'type': 'object', 'additionalProperties': False,
            'properties': {'capability': {'type': 'string', 'enum': list(CAPABILITIES)},
                'query': {'type': 'string', 'maxLength': 120, 'description': '仅组织机构名称或代码筛选'},
                'from_date': {'type': 'string', 'format': 'date', 'description': '校历开始日期YYYY-MM-DD'},
                'to_date': {'type': 'string', 'format': 'date', 'description': '校历结束日期YYYY-MM-DD，最多366天，后台分段查询'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50},
                'refresh': {'type': 'boolean', 'description': '忽略新鲜缓存，重新查询'}},
            'required': ['capability']}}


def _project(value, allowed, depth=0):
    if depth > 5:
        return None
    if isinstance(value, dict):
        return {key: _project(item, NESTED_FIELDS, depth + 1)
                for key, item in value.items() if key in allowed}
    if isinstance(value, list):
        return [_project(item, allowed, depth + 1) for item in value[:1500]]
    if isinstance(value, str):
        return value[:500]
    return value if value is None or type(value) in (bool, int, float) else None


class OfficialCampusQueries:
    def __init__(self, root=None, *, oauth=None, campus=None, client=None):
        self.oauth = oauth or JAccountService(root)
        self.campus = campus or CampusSSOService(self.oauth.root)
        self.client = client or httpx.Client(timeout=8, follow_redirects=False)
        self.owns_oauth, self.owns_campus, self.owns_client = oauth is None, campus is None, client is None

    def close(self):
        if self.owns_client:
            self.client.close()
        if self.owns_campus:
            self.campus.close()
        if self.owns_oauth:
            self.oauth.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _silent_basic(self, document, campus):
        cookies = campus.get('cookies', {})
        if not cookies.get('JAAuthCookie'):
            raise JAccountError('authorization_required', '本人资料需要basic授权；请先完成应用统一登录。')
        expected = redirect_parts(document.get('redirect_uri', ''))
        state = secrets.token_urlsafe(32)
        # Cookie只发送给jAccount域；单独jar不污染其他API请求。
        jar = httpx.Cookies()
        for name in ('JAAuthCookie', 'JATrustCookie'):
            if cookies.get(name):
                jar.set(name, cookies[name], domain='jaccount.sjtu.edu.cn', path='/')
        request = self.client.build_request('GET', AUTHORIZE_URL, params={
            'client_id': document['client_id'], 'response_type': 'code', 'scope': 'basic',
            'redirect_uri': document['redirect_uri'], 'state': state}, cookies=jar)
        for _ in range(6):
            response = self.client.send(request, follow_redirects=False)
            if not response.is_redirect:
                if response.status_code == 400:
                    raise JAccountError('scope_denied', '交大未授予此应用basic权限。')
                raise JAccountError('authorization_required', '校园会话需要重新认证，请完成一次应用统一登录。')
            target = urljoin(str(response.url), response.headers.get('location', ''))
            parsed = urlsplit(target)
            query = parse_qs(parsed.query)
            if query.get('code') or query.get('error'):
                if ((parsed.scheme, parsed.netloc, parsed.path, parsed.fragment) !=
                        (expected.scheme, expected.netloc, expected.path, '') or
                        len(query.get('state', [])) != 1 or
                        not secrets.compare_digest(query['state'][0], state)):
                    raise JAccountError('invalid_state', '统一授权回调校验失败，原连接已保留。')
                if query.get('error') or len(query.get('code', [])) != 1:
                    raise JAccountError('authorization_required', '本次basic授权未完成，原连接已保留。')
                return self.oauth._token_request(document, {'grant_type': 'authorization_code',
                    'code': query['code'][0], 'redirect_uri': document['redirect_uri']}, ['basic'])
            if (parsed.scheme != 'https' or parsed.hostname != 'jaccount.sjtu.edu.cn'
                    or parsed.port not in (None, 443) or parsed.username or parsed.password):
                raise JAccountError('invalid_callback', '统一授权返回了不支持的跳转，原连接已保留。')
            # 接收jAccount签发的Cookie，但从不请求外部回调地址。
            for cookie in self.client.cookies.jar:
                if cookie.domain.lstrip('.') == 'jaccount.sjtu.edu.cn':
                    jar.jar.set_cookie(cookie)
            request = self.client.build_request('GET', target, cookies=jar)
        raise JAccountError('authorization_required', '校园会话未能自动完成授权，请重新统一登录。')

    def _basic_token(self, document, campus, state):
        try:
            return self._obtain_basic_token(document, campus, state)
        except (httpx.HTTPError, ValueError):
            raise JAccountError('network', '校园授权服务暂不可用，原连接已保留。') from None

    def _obtain_basic_token(self, document, campus, state):
        current = document.get('user_token', {})
        if 'basic' in current.get('scopes', []):
            return self.oauth._access_token()
        token = state.get('token', {})
        if token.get('access_token') and token.get('expires_at', 0) > self.oauth.clock() + 30:
            return token['access_token']
        if token.get('refresh_token'):
            try:
                fresh = self.oauth._token_request(document, {'grant_type': 'refresh_token',
                    'refresh_token': token['refresh_token']}, ['basic'])
                fresh['refresh_token'] = fresh.get('refresh_token') or token['refresh_token']
            except JAccountError as exc:
                if exc.code != 'authorization_required':
                    raise
                fresh = self._silent_basic(document, campus)
        else:
            fresh = self._silent_basic(document, campus)
        if 'basic' not in fresh.get('scopes', []):
            raise JAccountError('scope_denied', '此次授权没有授予basic权限。')
        state['token'] = fresh
        # 不替换课表生产令牌；辅助令牌放在现有本机认证加密存储中。
        latest = self.oauth._read()
        latest['basic_queries'] = state
        self.oauth._write(latest)
        return fresh['access_token']

    def _read_api(self, capability, params, token):
        try:
            response = self.client.get(API_ORIGIN + PATHS[capability], params=params,
                headers={'Accept': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
            try:
                body = response.json() if len(response.content) <= 2_097_152 else {}
            except ValueError:
                # 授权拒绝不能误判为网络异常并回退到旧缓存。
                if response.status_code not in {401, 403}:
                    raise
                body = {}
        except (httpx.HTTPError, ValueError):
            raise JAccountError('network', '交大官方查询暂不可用，请稍后重试。') from None
        errno = body.get('errno') if isinstance(body, dict) else None
        if response.status_code == 401 or errno == 10007:
            raise JAccountError('authorization_required', '交大拒绝此用户令牌，请重新统一登录。')
        if response.status_code == 403 or errno == 10010:
            raise JAccountError('scope_denied', '交大官方接口未开放此次查询权限。')
        if response.status_code != 200 or type(errno) is not int or errno != 0:
            raise JAccountError('api_rejected', '交大官方接口未能返回查询结果。')
        rows = body.get('entities')
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows) or body.get('nextToken'):
            raise JAccountError('invalid_response', '交大官方查询返回了不完整的数据。')
        if len(rows) > 1500:
            raise JAccountError('incomplete_content', '官方数据超出单次查询范围。')
        return [_project(row, FIELDS[capability]) for row in rows]

    def _calendar_rows(self, params):
        start, end = date.fromisoformat(params['from']), date.fromisoformat(params['to'])
        cursor, rows = start, {}
        while cursor <= end:
            stop = min(end, cursor + timedelta(days=91))
            batch = self._read_api('calendar', {'from': cursor.isoformat(), 'to': stop.isoformat()}, None)
            for row in batch:
                try:
                    if type(row.get('day')) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', row['day']):
                        raise ValueError()
                    day = date.fromisoformat(row['day'])
                    if not cursor <= day <= stop or type(row.get('type')) is not int or row['type'] not in CALENDAR_TYPES:
                        raise ValueError()
                    if day in rows and rows[day] != row:
                        raise ValueError()
                except (ValueError, TypeError):
                    raise JAccountError('invalid_response', '官方校历日期或类型无效，未生成放假结论。') from None
                rows[day] = row
            cursor = stop + timedelta(days=1)
        return [rows[day] for day in sorted(rows)]

    def query(self, raw):
        if (type(raw) is not dict or set(raw) - {'capability', 'query', 'from_date', 'to_date', 'limit', 'refresh'}
                or raw.get('capability') not in CAPABILITIES):
            raise JAccountError('invalid_params', '官方查询参数无效。')
        capability, limit = raw['capability'], raw.get('limit', 20)
        text, refresh = raw.get('query', ''), raw.get('refresh', False)
        if (type(limit) is not int or not 1 <= limit <= 50 or type(refresh) is not bool
                or type(text) is not str or len(text) > 120 or any(ord(c) < 32 for c in text)):
            raise JAccountError('invalid_params', '官方查询筛选条件无效。')
        if ((capability != 'organizations' and text) or
                (capability != 'calendar' and {'from_date', 'to_date'} & set(raw))):
            raise JAccountError('invalid_params', '该查询不接受组织筛选或校历日期。')
        params = {}
        if capability == 'calendar':
            try:
                for name in ('from_date', 'to_date'):
                    if name in raw and (type(raw[name]) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw[name])):
                        raise ValueError()
                today = datetime.fromtimestamp(self.oauth.clock(), timezone(timedelta(hours=8))).date()
                start = date.fromisoformat(raw.get('from_date', today.isoformat()))
                end = date.fromisoformat(raw.get('to_date', (start + timedelta(days=6)).isoformat()))
                if not 0 <= (end - start).days <= 365:
                    raise ValueError()
                params = {'from': start.isoformat(), 'to': end.isoformat()}
            except (ValueError, TypeError):
                raise JAccountError('invalid_params', '校历日期须为YYYY-MM-DD，区间最多366天，后台分段查询且结束不早于开始。') from None
        if capability == 'status':
            status = self.oauth.status()
            return {'state': status['state'], 'official_api': True, 'browser_opened': False,
                    'available_queries': list(CAPABILITIES[1:]),
                    'personal_queries_require': 'basic', 'public_queries': ['organizations', 'calendar']}
        # 个人缓存与校园清除/切换互斥，避免退出后返回上一账号的资料。
        with self.campus._transaction(), self.oauth._transaction():
            document, campus = self.oauth._read(), self.campus._read()
            if capability in PERSONAL:
                if campus.get('disabled') or not self.oauth.status()['authorized']:
                    raise JAccountError('authorization_required', '请先完成应用统一登录后查询本人资料。')
                binding = hashlib.sha256(json.dumps([document.get('client_id'), campus.get('generation'),
                    campus.get('cookies', {}).get('JAAuthCookie'), document.get('manual_login_count')]).encode()).hexdigest()
                state = document.get('basic_queries', {})
                if state.get('binding') != binding:
                    state = {'binding': binding, 'cache': {}}
                field = 'basic_queries'
            else:
                field = 'public_queries'
                state = document.get(field, {'cache': {}})
            key = capability + json.dumps(params, sort_keys=True)
            entry = state.get('cache', {}).get(key, {})
            if entry.get('schema_version') != 1:
                entry = {}
            now = self.oauth.clock()
            age = now - entry.get('queried_at', 0)
            cached, stale = not refresh and bool(entry) and 0 <= age < TTL[capability], False
            if not cached:
                try:
                    token = self._basic_token(document, campus, state) if capability in PERSONAL else None
                    try:
                        rows = self._calendar_rows(params) if capability == 'calendar' else self._read_api(capability, params, token)
                    except JAccountError as exc:
                        if capability not in PERSONAL or exc.code != 'authorization_required':
                            raise
                        if 'basic' in document.get('user_token', {}).get('scopes', []):
                            token = self.oauth._access_token(force=True, rejected=token)
                        else:
                            state.get('token', {})['expires_at'] = 0
                            token = self._basic_token(document, campus, state)
                        rows = self._calendar_rows(params) if capability == 'calendar' else self._read_api(capability, params, token)
                    entry = {'schema_version': 1, 'queried_at': now, 'items': rows}
                    cache = state.setdefault('cache', {})
                    cache.pop(key, None)
                    cache[key] = entry
                    while len(cache) > 12:
                        cache.pop(next(iter(cache)))
                    latest = self.oauth._read()
                    latest.setdefault('version', 1)
                    latest[field] = state
                    self.oauth._write(latest)
                except JAccountError as exc:
                    if exc.code in {'scope_denied', 'authorization_required'} and entry:
                        state.get('cache', {}).pop(key, None)
                        latest = self.oauth._read()
                        latest.setdefault('version', 1)
                        latest[field] = state
                        self.oauth._write(latest)
                    if exc.code != 'network' or not entry or not 0 <= age < TTL[capability] * 2:
                        raise
                    cached, stale = True, True
            items = entry['items']
            if text:
                items = [item for item in items if text.casefold() in str(item.get('organizeName', '')).casefold()
                         or text.casefold() in str(item.get('organizeId', '')).casefold()]
            result = {'capability': capability, 'state': 'cached_stale' if stale else 'verified_data' if items else 'verified_empty',
                'source': API_ORIGIN + PATHS[capability], 'queried_at':
                    datetime.fromtimestamp(entry['queried_at'], timezone.utc).isoformat(),
                'cached': cached, 'stale': stale, 'browser_opened': False,
                'items': items[:limit], 'count': min(len(items), limit), 'total': len(items),
                'truncated': len(items) > limit, 'query': text, 'date_range': params}
            if stale:
                result['note'] = '官方服务暂不可用，返回有时间标记的旧缓存，请勿视为最新结果。'
            if capability == 'calendar':
                result.update(calendar_summary(items, params))
                result['note'] = '仅学校日期类型，不表示个人日程。holiday_periods从整个查询区间计算；items可能分页截断，区间边界和数据缺失不可当作假期真正起止。寒暑假必须依据type=4/5，周末/节假日不可当寒暑假。'
            if capability == 'rights':
                result['note'] = '仅本应用内业务权限，不是OAuth授权范围。'
            return result


def query_official_campus(raw, *, root=None):
    with OfficialCampusQueries(root) as service:
        return service.query(raw)
