"""学校模型连接的本机业务服务：检查、保存、验证与配置接入。"""
from __future__ import annotations

import threading

import httpx

from .ai_classifier import ALLOWED_AI_MODELS
from .ai_keychain import load_keyring_module, validate_ai_api_key
from .unified_keychain import SCHOOL_MODEL_SERVICE as KEY_SERVICE
from .school_model_protocol import (
    Application, AUTH_HOSTS, COOKIE_DOMAINS, FORM, MODEL_BASE, PORTAL,
    SchoolApplicationClient, SchoolModelError, account_revision, applications, step_metadata,
)

KEY_ACCOUNT = 'zhiyuan-api-key'

def save_school_key(key):
    try:
        backend = load_keyring_module()
        # 明确的一键导入才请求本应用已有统一授权；不逐站点迁移或重复授权。
        initialize = getattr(backend, 'initialize', None)
        if callable(initialize) and backend.status().get('state') not in {'ready', 'migration_required'}:
            state = initialize(retry=True, interactive=True, migrate_interactively=False)
            if state.get('state') not in {'ready', 'migration_required'}:
                raise SchoolModelError('本机安全存储尚未授权，密钥没有保存。')
        backend.set_password(KEY_SERVICE, KEY_ACCOUNT, validate_ai_api_key(key))
    except Exception:
        raise SchoolModelError('学校 API Key 未能保存到系统安全存储，请检查本机凭据授权。') from None


def school_key_saved():
    from .credential_store import keychain_item_exists
    return keychain_item_exists(KEY_SERVICE, KEY_ACCOUNT)


def probe_model(key, model, *, transport=None):
    """真实查询模型列表与一条最小文本调用，结果不含服务端正文。"""
    try:
        with httpx.Client(transport=transport, timeout=30, follow_redirects=False,
                          headers={'Authorization': 'Bearer ' + key}) as client:
            response = client.get(MODEL_BASE + '/models')
            response.raise_for_status()
            models = [r['id'] for r in response.json().get('data', []) if isinstance(r, dict) and r.get('id') in ALLOWED_AI_MODELS]
            if not models:
                raise SchoolModelError('密钥已保存，但没有应用支持的可用模型。', 'saved_unverified')
            selected = model if model in models else 'deepseek-chat' if 'deepseek-chat' in models else models[0]
            # 深度思考也消耗输出预算；过小的验证预算会只有思考而没有答案。
            budget = 512 if selected == 'deepseek-reasoner' else 16
            for limit in (budget, 1024):
                response = client.post(MODEL_BASE + '/chat/completions', json={
                    'model': selected, 'messages': [{'role': 'user', 'content': '只回复 OK'}], 'max_tokens': limit})
                response.raise_for_status()
                choices = response.json().get('choices', [])
                choice = choices[0] if choices else {}
                content = choice.get('message', {}).get('content')
                if isinstance(content, str) and content.strip():
                    return {'models': models, 'model': selected, 'text_verified': True}
                # 只有明确的预算截断重试一次，不把思考内容当成回答。
                if choice.get('finish_reason') != 'length':
                    break
            raise SchoolModelError('密钥已保存，但模型没有返回文本。', 'saved_unverified')
    except SchoolModelError:
        raise
    except Exception:
        raise SchoolModelError('密钥已保存，但模型请求未通过，请检查额度或稍后重试。', 'saved_unverified') from None


class SchoolModelBinding:
    """异步状态机；检查不保存，导入重读且核对账号和设置版本。"""
    def __init__(self, snapshot, configuration, apply, *, saver=save_school_key,
                 saved=school_key_saved, client_factory=SchoolApplicationClient, probe=probe_model, activate=None):
        self.snapshot, self.configuration, self.apply = snapshot, configuration, apply
        self.saver, self.saved, self.client_factory, self.probe = saver, saved, client_factory, probe
        self.activate = activate
        self.lock = threading.RLock()
        self.generation = 0
        self.closed = False
        self.state = {'phase': 'idle', 'message': '', 'applied': False, 'has_key': False,
                      'saved': False, 'active': False, 'text_verified': False, 'records': [], 'stage': 'idle'}

    def status(self):
        with self.lock:
            # 内部配置检查点不属于UI结果；只提供业务进度及不透明版本。
            allowed = {'phase', 'stage', 'message', 'applied', 'has_key', 'saved', 'active',
                       'text_verified', 'records', 'selected_instance', 'account_revision',
                       'settings_revision', 'models', 'model'}
            result = {k: v for k, v in self.state.items() if k in allowed}
            result['records'] = [dict(record) for record in result['records']]
        # 条目存在不等于调用通过；跨重启状态不会伪造验证成功。
        if not result['saved']:
            try:
                result['saved'] = bool(self.saved())
            except Exception:
                pass
        return result

    def reset(self):
        with self.lock:
            self.generation += 1
            self.state = dict(self.state, phase='idle', stage='idle', has_key=False, applied=False, active=False,
                              text_verified=False, records=[], account_revision=None, settings_revision=None)

    def close(self):
        with self.lock:
            self.closed = True
            self.generation += 1

    def start(self, operation, *, account_revision_value=None, settings_revision=None, instance_id=None, connect_current=False):
        if operation not in {'check', 'import'}:
            raise SchoolModelError('不支持的学校 API 操作。')
        if type(connect_current) is not bool or (operation != 'import' and connect_current):
            raise SchoolModelError('学校连接方式无效。')
        with self.lock:
            if self.closed:
                raise SchoolModelError('应用正在退出。')
            if self.state['phase'] in {'checking', 'importing'}:
                return self.status()
            expected = dict(self.state)
            if operation == 'import' and (not expected.get('has_key') or
                    account_revision_value != expected.get('account_revision') or settings_revision != expected.get('settings_revision')):
                raise SchoolModelError('登录或配置检查已失效，请重新获取状态。', 'conflict')
            if instance_id is not None and not any(r['instance_id'] == instance_id for r in expected['records']):
                raise SchoolModelError('请选择本次查询返回的申请记录。', 'conflict')
            self.generation += 1
            generation = self.generation
            self.state = dict(expected, phase='checking' if operation == 'check' else 'importing', message='正在读取本人申请…',
                              stage='login', text_verified=False, active=False)
        threading.Thread(target=self._work, args=(operation, expected, generation, instance_id, connect_current), daemon=True).start()
        return self.status()

    def _set(self, generation, **changes):
        with self.lock:
            if self.closed or self.generation != generation:
                return False
            self.state.update(changes)
            return True

    def _work(self, operation, expected, generation, instance_id, connect_current=False):
        client = None
        try:
            rows = self.snapshot()
            revision = account_revision(rows)
            config = self.configuration()
            if operation == 'import' and (revision != expected['account_revision'] or config != expected['configuration']):
                raise SchoolModelError('账号或模型配置已改变，请重新获取。', 'conflict')
            self._set(generation, stage='applications', message='正在查询本人已办结的申请…')
            client = self.client_factory(rows)
            records = client.list_applications()
            if not records:
                self._set(generation, phase='not_applied', stage='done', message='没有已办结的致远一号申请；请先在交我办申请并等待审批。',
                          applied=False, has_key=False, records=[])
                return
            record = next((r for r in records if r.instance_id == instance_id), None) if instance_id else records[0]
            if record is None:
                raise SchoolModelError('选中的申请已不在本人记录中，请重新获取。', 'conflict')
            self._set(generation, applied=True, records=[r.dto() for r in records],
                      selected_instance=record.instance_id, account_revision=revision,
                      settings_revision=config['revision'])
            self._set(generation, stage='key', message='已找到申请，正在检查密钥是否签发…')
            record, key = self._resolve_key(client, records, record if instance_id else None)
            if operation == 'check':
                self._set(generation, phase='ready', stage='done', message='已找到可用密钥，可直接保存，无需复制。', has_key=True,
                          configuration=config, selected_instance=record.instance_id)
                return
            # 密钥落盘前再次读取原生身份与设置；clear/close使旧任务失效。
            latest_revision = account_revision(self.snapshot())
            with self.lock:
                if self.closed or self.generation != generation:
                    return
                if latest_revision != revision or self.configuration() != config:
                    raise SchoolModelError('账号或模型配置在读取过程中改变，未保存。', 'conflict')
                self.state.update(stage='saving', message='正在保存到本机安全存储…')
                self.saver(key)
                self.state.update(saved=True, has_key=True, selected_instance=record.instance_id)
            self._set(generation, stage='model', message='密钥已保存，正在测试学校模型连接…')
            verified = self.probe(key, config['model'])
            if account_revision(self.snapshot()) != revision:
                raise SchoolModelError('账号在验证期间改变；未接入当前 AI，请重新获取。', 'conflict')
            with self.lock:
                if self.closed or self.generation != generation:
                    return
                # 配置有其他服务时只保存独立学校Key，禁止误写到该服务。
                if connect_current:
                    if self.activate is None:
                        raise SchoolModelError('学校密钥已保存，当前连接暂时无法切换。')
                    active = self.activate(key, verified['model'], config)
                else:
                    active = self.apply(key, verified['model'], config) if config['base_url'].rstrip('/') == MODEL_BASE else False
                self.state.update(phase='connected', stage='done', message='学校 API 已保存，模型文本调用通过。' if active else '学校 API 已独立保存并通过测试；现有 AI 连接保持不变。',
                                  active=bool(active), **verified)
        except SchoolModelError as error:
            self._set(generation, phase=error.phase, stage='blocked', message=str(error), has_key=False if error.phase in {'needs_login', 'conflict', 'key_missing'} else self.status()['has_key'])
        except Exception:
            self._set(generation, phase='failed', stage='blocked', message='学校 API 自动获取未完成，请稍后重新获取。')
        finally:
            if client is not None:
                try:client.close()
                except Exception:pass

    @staticmethod
    def _resolve_key(client, records, selected):
        """按用户选择或有效性选取记录；无密钥只影响当前候选。"""
        for record in [selected] if selected is not None else records:
            try:
                return record, client.read_key(record)
            except SchoolModelError as error:
                if error.phase != 'key_missing' or selected is not None:
                    raise
        raise SchoolModelError('本人已办结申请中尚未找到已签发的 API Key。', 'key_missing')
