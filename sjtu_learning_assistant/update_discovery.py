"""固定官方版本的只读发现缓存；不下载或安装应用。"""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import threading
import sys
import time
from typing import Callable

import httpx

from . import __version__
from .update_service import (
    InvalidUpdateMetadataError, UpdateCheck, UpdateService, UpdateServiceError, UpdateCheckCancelledError,
    update_metadata_budget,
)

SUCCESS_CACHE_SECONDS = 4 * 60 * 60
FAILURE_CACHE_SECONDS = 5 * 60
SHARED_WAIT_SECONDS = 45


def discovery_error(error: UpdateServiceError) -> dict:
    """固定错误码和提示，不返回上游正文或任意异常字符串。"""
    code = 'unavailable'
    chain: BaseException | None = error
    for _ in range(8):
        if chain is None:
            break
        if isinstance(chain, httpx.TimeoutException):
            code = 'timeout'
            break
        if isinstance(chain, httpx.HTTPStatusError):
            code = 'rate_limited' if chain.response.status_code in (403, 429) else 'unavailable'
            break
        if isinstance(chain, (httpx.RequestError, OSError)):
            code = 'network'
        chain = chain.__cause__ or chain.__context__
    if isinstance(error, InvalidUpdateMetadataError):
        code = 'invalid_metadata'
    messages = dict(timeout='官方版本检查超时，稍后会再次检查。',
        rate_limited='GitHub 暂时限制版本检查，稍后会再次检查。',
        network='暂时无法连接官方版本服务，稍后会再次检查。',
        invalid_metadata='官方版本信息暂时无法确认，已保留上次结果。',
        unavailable='官方版本检查暂时不可用，已保留上次结果。')
    return dict(code=code, message=messages[code], retryable=code != 'invalid_metadata')


class UpdateDiscovery:
    """同进程合并在途读取，成功四小时缓存，失败短暂冷却并保留候选。"""
    def __init__(self, service: UpdateService, *, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] | None = None):
        self.service = service
        self.clock = clock
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.lock = threading.Lock()
        self.pending: Future | None = None
        self.result: UpdateCheck | None = None
        self.error: dict | None = None
        self.checked_at: str | None = None
        self.last_success_at: str | None = None
        self.next_check_at: str | None = None
        self.next_due = 0.0
        self.closed = False
        self.cancel_event = threading.Event()
        self.idle = threading.Event()
        self.idle.set()

    def close(self) -> bool:
        """关窗立即唤醒共同等待者，网络流由请求 owner 在退出时关闭。"""
        with self.lock:
            self.closed = True
            self.cancel_event.set()
            if self.pending is not None and not self.pending.done():
                self.pending.set_exception(UpdateCheckCancelledError("应用正在关闭，官方版本检查已停止。"))
            self.pending = None
        # 原生流经短间隔观察和读检查退出；DNS 尚未返回时有界结束等待。
        return self.idle.wait(timeout=1)

    def _snapshot(self, *, cached: bool) -> dict:
        if self.result is not None:
            payload = asdict(self.result)
        else:
            version = self.service.current_version or __version__
            payload = dict(current_version=version, latest_version=version,
                update_available=False, release=None, download_plan=None)
        payload['discovery'] = dict(checked_at=self.checked_at,
            last_success_at=self.last_success_at, next_check_at=self.next_check_at,
            cached=cached, stale=self.error is not None and self.result is not None,
            error=dict(self.error) if self.error else None)
        return payload

    def read(self) -> dict:
        with self.lock:
            if self.closed:
                raise UpdateCheckCancelledError("应用正在关闭，官方版本检查已停止。")
            if self.pending is not None:
                pending, leader = self.pending, False
            elif self.clock() < self.next_due:
                return self._snapshot(cached=True)
            else:
                pending = self.pending = Future()
                leader = True
                self.idle.clear()
        if not leader:
            # 无额外工作线程；共享请求中的调用者只等待有界网络检查。
            try:
                pending.result(timeout=SHARED_WAIT_SECONDS)
            except TimeoutError:
                if pending.done():
                    # leader 自身的非预期 TimeoutError 仍遵循错误传播契约。
                    raise
                # 等待超时不取消共同请求，也不覆盖正在生成的缓存。
                with self.lock:
                    if self.closed:
                        raise UpdateCheckCancelledError("应用正在关闭，官方版本检查已停止。")
                    payload = self._snapshot(cached=True)
                payload['discovery']['stale'] = payload['release'] is not None
                payload['discovery']['error'] = dict(code='timeout',
                    message='官方版本检查仍在进行，稍后会再次检查。', retryable=True)
                return payload
            with self.lock:
                if self.closed:
                    raise UpdateCheckCancelledError("应用正在关闭，官方版本检查已停止。")
                return self._snapshot(cached=True)
        try:
            result = None
            error = None
            try:
                with update_metadata_budget(cancel_event=self.cancel_event):
                    result = self.service.check(prefer_portable=sys.platform != 'win32')
            except UpdateServiceError as failure:
                error = discovery_error(failure)
            with self.lock:
                if self.closed:
                    raise UpdateCheckCancelledError("应用正在关闭，官方版本检查已停止。")
                now = self.now()
                self.checked_at = now.isoformat()
                self.error = error
                seconds = FAILURE_CACHE_SECONDS if error else SUCCESS_CACHE_SECONDS
                self.next_due = self.clock() + seconds
                self.next_check_at = (now + timedelta(seconds=seconds)).isoformat()
                if result is not None:
                    self.result = result
                    self.last_success_at = self.checked_at
                payload = self._snapshot(cached=False)
                if not pending.done():
                    pending.set_result(None)
                self.pending = None
                return payload
        except BaseException as failure:
            with self.lock:
                if not pending.done():
                    pending.set_exception(failure)
                self.pending = None
            raise
        finally:
            self.idle.set()
