"""桌面记忆管理入口；用户能查看、修正、关闭和删除持久偏好。"""
from __future__ import annotations

from pathlib import Path

from .database import APP_SUPPORT_DIR
from .user_memory import UserMemoryError, UserMemoryStore


class UserMemoryService:
    def _user_memory(self, profile='default'):
        if profile not in {'default', 'secondary'}:
            raise UserMemoryError('记忆账户无效。')
        with self._client_lock:
            stores = getattr(self, '_user_memory_stores', None)
            if stores is None:
                stores = self._user_memory_stores = {}
            if profile not in stores:
                path = getattr(self.settings_store, 'path', None)
                root = Path(path).parent if isinstance(path, (str, Path)) else APP_SUPPORT_DIR
                stores[profile] = UserMemoryStore(root / 'memory', profile=profile)
            return stores[profile]

    def user_memory_status(self, *, profile='default'):
        return self._user_memory(profile).list()

    def user_memory_preview(self, *, query, profile='default'):
        return self._user_memory(profile).recall(query, context_only=True)

    def user_memory_update(self, *, domain, key, value, expected_version=None, profile='default'):
        return self._user_memory(profile).update(domain, key, value, expected_version=expected_version)

    def user_memory_delete(self, *, domain, key, expected_version=None, profile='default'):
        return self._user_memory(profile).delete(domain, key, expected_version=expected_version)

    def user_memory_clear(self, *, domain=None, profile='default'):
        return self._user_memory(profile).clear(domain=domain)

    def user_memory_enabled(self, *, enabled, domain=None, profile='default'):
        return self._user_memory(profile).set_enabled(enabled, domain=domain)
