"""本机模型请求用量：仅保存计数、用途分类与来源标签，不保存提示词、响应、地址或凭据。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Any
from uuid import uuid4
from weakref import WeakSet

from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from .models import ProviderUsage

logger = logging.getLogger(__name__)

# 精简直观的一级分类；更细的来源标签保存在 source 列与系统日志中，方便追溯与再分类。
USAGE_CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("chat", "AI 对话", "对话问答与工具调用"),
    ("background_files", "后台文件处理", "课件解析、字幕总结与归档"),
    ("course_wiki", "课程 Wiki", "课程知识地图与知识点编译"),
    ("other", "其他", "连接测试与其他请求"),
)
USAGE_CATEGORY_IDS = frozenset(item[0] for item in USAGE_CATEGORIES)
USAGE_CATEGORY_META = {
    category_id: {"id": category_id, "label": label, "description": description}
    for category_id, label, description in USAGE_CATEGORIES
}

# 将细粒度业务来源映射到简洁的一级统计分类，同时保留原始 source 供系统日志与复核使用。
_SOURCE_TO_CATEGORY: dict[str, str] = {
    "chat": "chat",
    "chat_legacy": "chat",
    "background_files": "background_files",
    "transcript": "background_files",
    "classification": "background_files",
    "course_wiki": "course_wiki",
    "connection_test": "other",
    "other": "other",
}

_current_usage_scope: ContextVar[tuple[str, str] | None] = ContextVar(
    "sjtu_provider_usage_scope", default=None
)
_schema_checked_engines: WeakSet[Engine] = WeakSet()
_schema_check_lock = threading.Lock()


def normalize_usage_category(value: str | None) -> str:
    if value in USAGE_CATEGORY_IDS:
        return value
    if value in _SOURCE_TO_CATEGORY:
        return _SOURCE_TO_CATEGORY[value]
    return "other"


def _normalize_source(value: str | None, fallback: str) -> str:
    if type(value) is str and value.strip():
        return value.strip()[:48]
    return fallback[:48]


@contextmanager
def usage_scope(category: str, *, source: str | None = None, override: bool = True):
    """在当前调用栈中标记模型用量归属类别与细粒度来源；override=False 保留上层更细分类。"""
    src = _normalize_source(source or category, "other")
    normalized = normalize_usage_category(category)
    current = _current_usage_scope.get()
    if not override and current is not None and current[0] in USAGE_CATEGORY_IDS:
        yield current[0]
        return
    token = _current_usage_scope.set((normalized, src))
    try:
        yield normalized
    finally:
        _current_usage_scope.reset(token)


class ScopedAIClient:
    """为共享 AI 客户端绑定默认用量分类与来源，跨线程调用也能准确归类。"""

    def __init__(self, client: Any, category: str, *, source: str | None = None) -> None:
        self._client = client
        self._category = normalize_usage_category(category)
        self._source = _normalize_source(source or category, self._category)

    def close(self) -> None:
        # 仅作为分类代理，不关闭底层共享客户端（由持有者负责生命周期）。
        return None

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if not callable(attr):
            return attr

        def wrapped(*args: Any, **kwargs: Any) -> Any:
            with usage_scope(self._category, source=self._source):
                return attr(*args, **kwargs)

        return wrapped


def _ensure_schema_and_backfill(engine: Engine) -> None:
    with _schema_check_lock:
        if engine in _schema_checked_engines:
            return
        with engine.begin() as connection:
            inspector = inspect(connection)
            if inspector.has_table("provider_usage"):
                columns = {
                    str(column["name"])
                    for column in inspector.get_columns("provider_usage")
                }
                if "category" not in columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE provider_usage ADD COLUMN category VARCHAR(32)"
                    )
                if "source" not in columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE provider_usage ADD COLUMN source VARCHAR(48)"
                    )
                # 将旧版未分类的历史记录（category IS NULL）依据本机 ai_usage_records 精确回填：
                # 1) 匹配到对话任务账本 ai_usage_records 的记录归为 chat；
                # 2) 其余升级前非对话请求均为后台课件/字幕/归档处理，归为 background_files。
                null_count = connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM provider_usage WHERE category IS NULL"
                ).scalar()
                if null_count:
                    chat_backfilled = 0
                    if inspector.has_table("ai_usage_records"):
                        res = connection.exec_driver_sql(
                            """
                            UPDATE provider_usage
                            SET category = 'chat', source = 'backfill_ai_usage_records'
                            WHERE category IS NULL
                              AND EXISTS (
                                SELECT 1 FROM ai_usage_records u
                                WHERE u.model = provider_usage.model
                                  AND ABS(julianday(provider_usage.created_at) - julianday(u.created_at)) <= (5.0 / 86400.0)
                                  AND (
                                    (provider_usage.total_tokens IS NOT NULL AND provider_usage.total_tokens = u.total_tokens)
                                    OR (provider_usage.prompt_tokens IS NOT NULL AND provider_usage.prompt_tokens = u.prompt_tokens
                                        AND provider_usage.completion_tokens = u.completion_tokens)
                                    OR (provider_usage.total_tokens IS NULL AND u.total_tokens IS NULL)
                                  )
                              )
                            """
                        )
                        chat_backfilled = res.rowcount or 0
                    bg_res = connection.exec_driver_sql(
                        """
                        UPDATE provider_usage
                        SET category = 'background_files', source = 'backfill_background'
                        WHERE category IS NULL
                        """
                    )
                    bg_backfilled = bg_res.rowcount or 0
                    logger.info(
                        "provider_usage_backfill total=%s chat=%s background_files=%s",
                        null_count,
                        chat_backfilled,
                        bg_backfilled,
                    )
        _schema_checked_engines.add(engine)


def _format_metrics(calls: int, sums: tuple[int | None, ...], counts: tuple[int, ...]) -> dict[str, Any]:
    names = ("input", "output", "cache", "total")
    return {
        "calls": calls,
        "metrics": {
            name: {
                "tokens": sums[index],
                "reported_calls": counts[index],
                "missing_calls": calls - counts[index],
            }
            for index, name in enumerate(names)
        },
    }


def _empty_metrics() -> dict[str, Any]:
    return _format_metrics(0, (None, None, None, None), (0, 0, 0, 0))


class ProviderUsageLedger:
    def __init__(self, engine: Engine):
        self.engine = engine

    def record(
        self,
        model: str,
        usage: dict[str, int],
        *,
        category: str | None = None,
        source: str | None = None,
    ) -> None:
        _ensure_schema_and_backfill(self.engine)
        cache = usage.get(
            "cached_tokens",
            usage.get("prompt_cache_hit_tokens", usage.get("cache_read_input_tokens")),
        )
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        total = usage.get("total_tokens")
        if cache is not None and prompt is not None and cache > prompt:
            cache = None  # 矛盾的缓存口径不伪装成可相加的已知数。

        scope = _current_usage_scope.get()
        if category is not None:
            resolved_category = normalize_usage_category(category)
            resolved_source = _normalize_source(source or category, resolved_category)
        elif scope is not None:
            resolved_category, resolved_source = scope
            if source is not None:
                resolved_source = _normalize_source(source, resolved_source)
        else:
            resolved_category = "other"
            resolved_source = _normalize_source(source, "uncategorized")

        with Session(self.engine) as session, session.begin():
            session.add(
                ProviderUsage(
                    id=uuid4().hex,
                    model=model,
                    category=resolved_category,
                    source=resolved_source,
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    total_tokens=total,
                    cached_tokens=cache,
                    created_at=datetime.now(timezone.utc),
                )
            )
        # 写入精简结构化系统日志（仅计数与分类，不含任何正文或凭据），便于排查与再分类。
        logger.info(
            "provider_usage category=%s source=%s model=%s prompt=%s completion=%s cache=%s total=%s",
            resolved_category,
            resolved_source,
            model,
            prompt,
            completion,
            cache,
            total,
        )

    def summary(self, *, now: datetime | None = None) -> dict:
        _ensure_schema_and_backfill(self.engine)
        now = now or datetime.now().astimezone()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        result = {}
        columns = [
            ProviderUsage.prompt_tokens,
            ProviderUsage.completion_tokens,
            ProviderUsage.cached_tokens,
            ProviderUsage.total_tokens,
        ]
        with Session(self.engine) as session:
            for key, since in (
                ("today", start),
                ("week", start - timedelta(days=6)),
                ("all", None),
            ):
                utc_since = since.astimezone(timezone.utc) if since is not None else None
                statement = select(
                    func.count(ProviderUsage.id),
                    *[func.sum(column) for column in columns],
                    *[func.count(column) for column in columns],
                )
                if utc_since is not None:
                    statement = statement.where(ProviderUsage.created_at >= utc_since)
                row = session.execute(statement).one()
                period_payload = _format_metrics(
                    int(row[0] or 0),
                    (row[1], row[2], row[3], row[4]),
                    (int(row[5] or 0), int(row[6] or 0), int(row[7] or 0), int(row[8] or 0)),
                )

                category_statement = select(
                    ProviderUsage.category,
                    func.count(ProviderUsage.id),
                    *[func.sum(column) for column in columns],
                    *[func.count(column) for column in columns],
                ).group_by(ProviderUsage.category)
                if utc_since is not None:
                    category_statement = category_statement.where(
                        ProviderUsage.created_at >= utc_since
                    )
                category_accum: dict[str, dict[str, Any]] = {}
                for cat_row in session.execute(category_statement).all():
                    cat_id = normalize_usage_category(cat_row[0])
                    calls = int(cat_row[1] or 0)
                    sums = (cat_row[2], cat_row[3], cat_row[4], cat_row[5])
                    counts = (
                        int(cat_row[6] or 0),
                        int(cat_row[7] or 0),
                        int(cat_row[8] or 0),
                        int(cat_row[9] or 0),
                    )
                    existing = category_accum.get(cat_id)
                    if existing is None:
                        category_accum[cat_id] = {
                            "calls": calls,
                            "sums": list(sums),
                            "counts": list(counts),
                        }
                    else:
                        existing["calls"] += calls
                        for idx in range(4):
                            if sums[idx] is not None:
                                existing["sums"][idx] = (existing["sums"][idx] or 0) + sums[idx]
                            existing["counts"][idx] += counts[idx]

                by_category = []
                for category_id, label, description in USAGE_CATEGORIES:
                    bucket = category_accum.get(category_id)
                    metrics_block = (
                        _format_metrics(
                            bucket["calls"],
                            tuple(bucket["sums"]),
                            tuple(bucket["counts"]),
                        )
                        if bucket is not None
                        else _empty_metrics()
                    )
                    by_category.append(
                        {
                            "id": category_id,
                            "label": label,
                            "description": description,
                            **metrics_block,
                        }
                    )

                model_statement = select(
                    ProviderUsage.model,
                    func.count(ProviderUsage.id),
                    *[func.sum(column) for column in columns],
                    *[func.count(column) for column in columns],
                ).group_by(ProviderUsage.model)
                if utc_since is not None:
                    model_statement = model_statement.where(
                        ProviderUsage.created_at >= utc_since
                    )
                by_model = []
                for model_row in session.execute(model_statement).all():
                    model_name = str(model_row[0] or "unknown")
                    by_model.append(
                        {
                            "model": model_name,
                            **_format_metrics(
                                int(model_row[1] or 0),
                                (model_row[2], model_row[3], model_row[4], model_row[5]),
                                (
                                    int(model_row[6] or 0),
                                    int(model_row[7] or 0),
                                    int(model_row[8] or 0),
                                    int(model_row[9] or 0),
                                ),
                            ),
                        }
                    )
                by_model.sort(
                    key=lambda item: (
                        item["metrics"]["total"]["tokens"] or 0,
                        item["calls"],
                        item["model"],
                    ),
                    reverse=True,
                )

                period_payload["by_category"] = by_category
                period_payload["by_model"] = by_model
                result[key] = period_payload

            first = session.scalar(select(func.min(ProviderUsage.created_at)))
        return {
            "periods": result,
            "categories": [USAGE_CATEGORY_META[item[0]] for item in USAGE_CATEGORIES],
            "first_recorded_at": first.isoformat() if first else None,
            "timezone": str(now.tzinfo),
            "scope": "local_app_since_upgrade",
        }
