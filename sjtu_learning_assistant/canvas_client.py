"""Authenticated, pagination-safe Canvas REST client.

The client deliberately separates Canvas API requests from Canvas' pre-signed file
upload requests: bearer credentials are only ever sent to the configured origin.
"""
from __future__ import annotations

import mimetypes
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlencode, urlparse

import httpx
import idna

DEFAULT_BASE_URL = "https://oc.sjtu.edu.cn"
DEFAULT_PAGE_SIZE = 100
MAX_PAGES = 100


class CanvasError(RuntimeError):
    """Base error for Canvas operations."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        # HTTP status (401/403/429/5xx) so callers can tell re-auth, skip and retry apart.
        self.status_code = status_code


class CanvasNetworkError(CanvasError):
    """A transport failure; ``operation_uncertain`` means the server may have acted."""

    def __init__(self, message: str, *, operation_uncertain: bool = False) -> None:
        super().__init__(message)
        self.operation_uncertain = operation_uncertain


class CanvasProtocolError(CanvasError):
    """Canvas returned an invalid or unsafe response."""


_CANVAS_ID = re.compile(r"[1-9][0-9]{0,18}")
_CONTEXT_CODE = re.compile(r"course_[1-9][0-9]{0,18}")


def _canvas_id(value: int | str, label: str) -> str:
    if isinstance(value, bool):
        raise CanvasProtocolError(f"{label}不正确。")
    result = str(value).strip()
    if _CANVAS_ID.fullmatch(result) is None:
        raise CanvasProtocolError(f"{label}不正确。")
    return result


def normalize_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    try:
        parsed = urlparse(value)
        # 越界/非数字端口、未闭合 IPv6 括号在 urlparse/访问 .port 时才抛 ValueError，
        # 必须在这里收敛，否则会以裸 ValueError 逃出客户端构造（用户配置错误显示为内部错误）。
        _ = parsed.port
        # urlparse 对畸形 A-label（如 xn--000.com）不报错，延迟到 httpx 发送期才抛
        # idna.IDNAError（ValueError 子类）且不被既有 httpx.HTTPError 捕获；配置期提前拒绝。
        # parsed.hostname 会去掉 IPv6 方括号（含冒号），IP 字面量不做 IDNA 编码。
        hostname = parsed.hostname
        if hostname and ":" not in hostname:
            idna.encode(hostname.lower().rstrip("."))
    except ValueError as exc:
        raise CanvasProtocolError("Canvas base URL 必须是有效的 HTTPS 站点地址。") from exc
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise CanvasProtocolError("Canvas base URL 必须是有效的 HTTPS 站点地址。")
    return value


class CanvasClient:
    """Small synchronous Canvas API client suitable for dependency injection.

    ``client`` is accepted primarily for applications/tests that manage an httpx
    transport themselves. It must use the same base origin as ``base_url``.
    """

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        timeout: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        if token and (not token.isascii() or not token.isprintable()):
            # httpx would raise UnicodeEncodeError (e.g. a copied zero-width space).
            raise CanvasProtocolError("Canvas Access Token 含有无效字符，请在 Canvas 重新复制后再保存。")
        resolved_base_url = base_url or (str(client.base_url) if client is not None else DEFAULT_BASE_URL)
        self.base_url = normalize_base_url(resolved_base_url)
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {token or ''}",
                "Accept": "application/json",
                "User-Agent": "SJTU-Learning-Assistant/CanvasClient",
            },
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
        )
        if client is not None and token:
            self._client.headers["Authorization"] = f"Bearer {token}"
        self._assert_same_origin(str(self._client.base_url))

    def __enter__(self) -> "CanvasClient":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    @staticmethod
    def _origin(url: str) -> tuple[str, str | None, int | None]:
        parsed = urlparse(url)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return parsed.scheme, parsed.hostname, port

    def _assert_same_origin(self, url: str) -> None:
        try:
            absolute = str(self._client.base_url.join(url))
            parsed = urlparse(absolute)
            foreign = (
                parsed.username is not None
                or parsed.password is not None
                or self._origin(absolute) != self._origin(self.base_url)
            )
        except (ValueError, httpx.InvalidURL) as exc:
            # 畸形端口（如 :99999）会让 urlparse().port 抛 ValueError，需收敛到 CanvasError 体系。
            raise CanvasProtocolError("Canvas 返回了无效链接，已停止以保护访问令牌。") from exc
        if foreign:
            raise CanvasProtocolError("Canvas 链接指向其他站点，已停止以保护访问令牌。")

    def _request(
        self,
        method: str,
        url: str,
        *,
        uncertain_on_error: bool = False,
        allow_redirect: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        self._assert_same_origin(url)
        try:
            response = self._client.request(method, url, follow_redirects=False, **kwargs)
        except httpx.InvalidURL as exc:
            # InvalidURL 直接继承 Exception，不被下面的 httpx.HTTPError 分支覆盖。
            raise CanvasProtocolError("Canvas 请求地址无效，已停止以保护访问令牌。") from exc
        except ValueError as exc:
            # 发送期 IDNA 编码失败（idna.IDNAError 是 ValueError 子类）同样无法被 httpx 分支捕获。
            raise CanvasProtocolError("Canvas 请求地址包含无效主机名，已停止以保护访问令牌。") from exc
        except httpx.ProxyError as exc:
            # 代理 CONNECT/SOCKS 握手失败发生在请求发往 Canvas 之前，写入不可能已到达服务器。
            raise CanvasNetworkError(
                "Canvas 请求未能发出（代理连接失败），请检查系统代理设置后重试。"
            ) from exc
        except (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.PoolTimeout,
            httpx.LocalProtocolError,
            httpx.UnsupportedProtocol,
        ) as exc:
            # 连接未建立或请求未发出：写入不可能到达服务器，不能标记为“结果不确定”，
            # 否则界面会提示“勿重复提交”而阻止离线恢复后的正常重试。
            raise CanvasNetworkError("Canvas 请求未能发出（无法建立连接），请检查网络后重试。") from exc
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise CanvasNetworkError(
                "Canvas API 网络请求失败。", operation_uncertain=uncertain_on_error
            ) from exc
        except httpx.HTTPError as exc:
            raise CanvasNetworkError(
                "Canvas API 请求失败。", operation_uncertain=uncertain_on_error
            ) from exc
        status = response.status_code
        if status == 401:
            raise CanvasError("Canvas Access Token 无效或已过期（HTTP 401）。", status_code=401)
        if status == 429 or (status == 403 and "rate limit exceeded" in response.text.lower()):
            raise CanvasError(f"Canvas 请求过于频繁（HTTP {status}），请稍后重试。", status_code=429)
        if status == 403:
            raise CanvasError("当前 Token 没有访问此 Canvas 资源的权限（HTTP 403）。", status_code=403)
        if allow_redirect and response.is_redirect:
            # 调用方（如文件上传确认链）自行逐跳校验同源并跟随。
            return response
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if uncertain_on_error and status in (502, 504):
                # 网关错误/超时时上游可能已执行写入，交由调用方先验证再决定，避免重复提交。
                error = CanvasNetworkError(
                    f"Canvas API 返回 HTTP {status}，服务器可能已处理该请求。",
                    operation_uncertain=True,
                )
                error.status_code = status
                raise error from exc
            raise CanvasError(f"Canvas API 返回 HTTP {status}。", status_code=status) from exc
        return response

    @staticmethod
    def _json(response: httpx.Response, expected: type = dict) -> Any:
        try:
            payload = response.json()
        except ValueError as exc:
            raise CanvasProtocolError("Canvas API 返回的不是有效 JSON。") from exc
        if not isinstance(payload, expected):
            raise CanvasProtocolError("Canvas API 返回了无法识别的数据格式。")
        return payload

    @classmethod
    def _write_json(cls, response: httpx.Response) -> dict[str, Any]:
        """Parse a 2xx write response; an unreadable body must not look like a plain failure."""
        try:
            return cls._json(response, dict)
        except CanvasProtocolError as exc:
            # 服务器已返回 2xx，写入很可能已生效；交由调用方回读验证，避免重复提交。
            error = CanvasNetworkError(
                "Canvas 已响应写入请求，但返回内容无法解析，服务器可能已处理该请求。",
                operation_uncertain=True,
            )
            error.status_code = response.status_code
            raise error from exc

    def _get_object(self, url: str, *, params: Any = None) -> dict[str, Any]:
        return self._json(self._request("GET", url, params=params), dict)

    def _paginate(
        self, url: str, *, params: Iterable[tuple[str, str]] | Mapping[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        next_url: str | None = url
        next_params = params
        records: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for _ in range(MAX_PAGES):
            if next_url is None:
                return records
            response = self._request("GET", next_url, params=next_params)
            page = self._json(response, list)
            if not all(isinstance(item, dict) for item in page):
                raise CanvasProtocolError("Canvas 列表包含无法识别的数据。")
            for item in page:
                identity = str(item.get("id", ""))
                if not identity or identity not in seen_ids:
                    records.append(item)
                    if identity:
                        seen_ids.add(identity)
            link = response.links.get("next")
            next_url = link.get("url") if link else None
            if not next_url:
                return records
            self._assert_same_origin(next_url)
            next_params = None
        raise CanvasProtocolError(f"分页超过安全上限 {MAX_PAGES} 页。")

    def courses(self) -> list[dict[str, Any]]:
        return self._paginate(
            "/api/v1/courses",
            params=[("enrollment_state", "active"), ("per_page", str(DEFAULT_PAGE_SIZE)), ("include[]", "term")],
        )

    def probe_course_access(self) -> dict[str, int | bool]:
        """Read one authenticated course batch without traversing the course library.

        ``course_count`` is the number read by this probe. It is a complete
        active-course count only when the response has no next-page relation.
        Full synchronization continues to use ``courses`` and its pagination.
        """
        response = self._request("GET", "/api/v1/courses", params=[
            ("enrollment_state", "active"), ("per_page", "1"),
        ])
        page = self._json(response, list)
        if any(type(row) is not dict or type(row.get("id")) is not int
               or row["id"] <= 0 for row in page):
            raise CanvasProtocolError("Canvas 课程列表包含无法识别的数据。")
        links = response.links
        if response.headers.get("Link") and not links:
            raise CanvasProtocolError("Canvas 返回了无法识别的分页信息。")
        has_next = False
        for relation, link in links.items():
            relations = set(relation.split())
            url = link.get("url")
            if (not relations or not relations <= {"next", "prev", "first", "last", "current"}
                    or not isinstance(url, str) or not url):
                raise CanvasProtocolError("Canvas 返回了无法识别的分页信息。")
            self._assert_same_origin(url)
            has_next = has_next or "next" in relations
        return {"course_count": len({row["id"] for row in page}),
                "course_count_complete": not has_next}

    list_courses = courses
    get_courses = courses

    def all_courses(self) -> list[dict[str, Any]]:
        return self._paginate("/api/v1/courses", params=[
            ("state[]", "available"), ("state[]", "completed"),
            ("per_page", str(DEFAULT_PAGE_SIZE)), ("include[]", "term"),
        ])

    def course(self, course_id: int | str) -> dict[str, Any]:
        return self._get_object(f"/api/v1/courses/{course_id}")

    get_course = course

    def assignments(self, course_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(
            f"/api/v1/courses/{course_id}/assignments",
            params=[("per_page", str(DEFAULT_PAGE_SIZE)), ("order_by", "due_at"), ("include[]", "submission")],
        )

    list_assignments = assignments
    get_assignments = assignments

    def assignment(self, course_id: int | str, assignment_id: int | str) -> dict[str, Any]:
        return self._get_object(
            f"/api/v1/courses/{course_id}/assignments/{assignment_id}",
            params=[("include[]", "submission")],
        )

    get_assignment = assignment

    def planner(self, *, start_date: str | None = None, end_date: str | None = None) -> list[dict[str, Any]]:
        params: list[tuple[str, str]] = [("per_page", str(DEFAULT_PAGE_SIZE))]
        if start_date:
            params.append(("start_date", start_date))
        if end_date:
            params.append(("end_date", end_date))
        return self._paginate("/api/v1/planner/items", params=params)

    get_planner_items = planner

    def modules(self, course_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(f"/api/v1/courses/{course_id}/modules", params={"per_page": DEFAULT_PAGE_SIZE})

    list_modules = modules
    get_modules = modules

    def module_items(self, course_id: int | str, module_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(
            f"/api/v1/courses/{course_id}/modules/{module_id}/items",
            params={"per_page": DEFAULT_PAGE_SIZE},
        )

    list_module_items = module_items
    get_module_items = module_items

    def files(self, course_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(f"/api/v1/courses/{course_id}/files", params={"per_page": DEFAULT_PAGE_SIZE})

    list_files = files
    get_files = files

    def file(self, file_id: int | str) -> dict[str, Any]:
        return self._get_object(f"/api/v1/files/{file_id}")

    get_file = file

    def pages(self, course_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(f"/api/v1/courses/{course_id}/pages", params={"per_page": DEFAULT_PAGE_SIZE})

    list_pages = pages
    get_pages = pages

    def page(self, course_id: int | str, page_url: str) -> dict[str, Any]:
        return self._get_object(f"/api/v1/courses/{course_id}/pages/{page_url}")

    get_page = page

    def announcements(self, course_id: int | str) -> list[dict[str, Any]]:
        return self._paginate(
            "/api/v1/announcements",
            params=[
                ("context_codes[]", f"course_{course_id}"),
                ("per_page", str(DEFAULT_PAGE_SIZE)),
                # Canvas defaults to the last 14 days without an explicit window.
                ("start_date", "2000-01-01T00:00:00Z"),
                ("end_date", "2100-01-01T00:00:00Z"),
            ],
        )

    list_announcements = announcements
    get_announcements = announcements

    def colors(self) -> dict[str, Any]:
        """Return the current user's Canvas context colors."""
        return self._get_object("/api/v1/users/self/colors")

    get_colors = colors
    user_colors = colors

    def calendar_events(
        self,
        context_codes: Sequence[str],
        start_date: str,
        end_date: str,
    ) -> list[dict[str, Any]]:
        if (
            isinstance(context_codes, (str, bytes))
            or not isinstance(context_codes, Sequence)
            or not 1 <= len(context_codes) <= 10
        ):
            raise CanvasProtocolError("日历课程范围不正确。")
        contexts: list[str] = []
        for value in context_codes:
            if type(value) is not str or _CONTEXT_CODE.fullmatch(value.strip()) is None:
                raise CanvasProtocolError("日历课程范围不正确。")
            context = value.strip()
            if context not in contexts:
                contexts.append(context)
        if not contexts:
            raise CanvasProtocolError("日历课程范围不正确。")
        for value in (start_date, end_date):
            if type(value) is not str or not value.strip() or len(value) > 64 or "\x00" in value:
                raise CanvasProtocolError("日历时间范围不正确。")
        params: list[tuple[str, str]] = [
            ("type", "assignment"),
            ("start_date", start_date.strip()),
            ("end_date", end_date.strip()),
            ("per_page", str(DEFAULT_PAGE_SIZE)),
        ]
        params.extend(("context_codes[]", value) for value in contexts)
        return self._paginate("/api/v1/calendar_events", params=params)

    list_calendar_events = calendar_events

    def course_users(self, course_id: int | str) -> list[dict[str, Any]]:
        course = _canvas_id(course_id, "课程 ID")
        return self._paginate(
            f"/api/v1/courses/{course}/users",
            params=[("per_page", str(DEFAULT_PAGE_SIZE)), ("include[]", "enrollments")],
        )

    list_course_users = course_users
    get_course_users = course_users

    def course_students(self, course_id: int | str) -> list[dict[str, Any]]:
        course = _canvas_id(course_id, "课程 ID")
        return self._paginate(
            f"/api/v1/courses/{course}/users",
            params=[
                ("per_page", str(DEFAULT_PAGE_SIZE)),
                ("enrollment_type[]", "student"),
                ("include[]", "enrollments"),
            ],
        )

    list_course_students = course_students

    def assignment_submissions(
        self, course_id: int | str, assignment_id: int | str
    ) -> list[dict[str, Any]]:
        course = _canvas_id(course_id, "课程 ID")
        assignment = _canvas_id(assignment_id, "作业 ID")
        return self._paginate(
            f"/api/v1/courses/{course}/assignments/{assignment}/submissions",
            params=[
                ("per_page", str(DEFAULT_PAGE_SIZE)),
                ("include[]", "submission_comments"),
            ],
        )

    list_assignment_submissions = assignment_submissions
    list_course_assignment_submissions = assignment_submissions

    def submission_for_user(
        self,
        course_id: int | str,
        assignment_id: int | str,
        student_id: int | str,
    ) -> dict[str, Any]:
        course = _canvas_id(course_id, "课程 ID")
        assignment = _canvas_id(assignment_id, "作业 ID")
        student = _canvas_id(student_id, "学生 ID")
        return self._get_object(
            f"/api/v1/courses/{course}/assignments/{assignment}/submissions/{student}",
            params=[("include[]", "submission_comments")],
        )

    get_user_submission = submission_for_user
    get_single_course_assignment_submission = submission_for_user

    def user_submissions(
        self, course_id: int | str, student_ids: Sequence[int | str]
    ) -> list[dict[str, Any]]:
        if (
            isinstance(student_ids, (str, bytes))
            or not isinstance(student_ids, Sequence)
            or not 1 <= len(student_ids) <= 50
        ):
            raise CanvasProtocolError("学生 ID 列表不正确。")
        course = _canvas_id(course_id, "课程 ID")
        students = list(dict.fromkeys(_canvas_id(value, "学生 ID") for value in student_ids))
        params: list[tuple[str, str]] = [
            ("grouped", "true"),
            ("per_page", str(DEFAULT_PAGE_SIZE)),
        ]
        params.extend(("student_ids[]", value) for value in students)
        return self._paginate(
            f"/api/v1/courses/{course}/students/submissions", params=params
        )

    list_user_submissions = user_submissions

    def update_user_submission(
        self,
        course_id: int | str,
        assignment_id: int | str,
        student_id: int | str,
        data: Sequence[tuple[str, str]],
    ) -> dict[str, Any]:
        course = _canvas_id(course_id, "课程 ID")
        assignment = _canvas_id(assignment_id, "作业 ID")
        student = _canvas_id(student_id, "学生 ID")
        if isinstance(data, (str, bytes)) or not isinstance(data, Sequence) or not 1 <= len(data) <= 2:
            raise CanvasProtocolError("评分更新参数不正确。")
        allowed = {"submission[posted_grade]", "comment[text_comment]"}
        normalized: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in data:
            if (
                not isinstance(item, (tuple, list))
                or len(item) != 2
                or type(item[0]) is not str
                or type(item[1]) is not str
                or item[0] not in allowed
                or item[0] in seen
                or len(item[1]) > 10_000
                or "\x00" in item[1]
            ):
                raise CanvasProtocolError("评分更新参数不正确。")
            seen.add(item[0])
            normalized.append((item[0], item[1]))
        response = self._request(
            "PUT",
            f"/api/v1/courses/{course}/assignments/{assignment}/submissions/{student}",
            data=dict(normalized),
            uncertain_on_error=True,
        )
        return self._write_json(response)

    def grade_submission(
        self,
        course_id: int | str,
        assignment_id: int | str,
        student_id: int | str,
        grade: str,
    ) -> dict[str, Any]:
        if type(grade) is not str:
            raise CanvasProtocolError("评分格式不正确。")
        return self.update_user_submission(
            course_id, assignment_id, student_id, [("submission[posted_grade]", grade)]
        )

    def update_grade(
        self,
        course_id: int | str,
        assignment_id: int | str,
        student_id: int | str,
        grade: str | None = None,
        comment: str | None = None,
    ) -> dict[str, Any]:
        data: list[tuple[str, str]] = []
        if grade is not None:
            if type(grade) is not str:
                raise CanvasProtocolError("评分格式不正确。")
            data.append(("submission[posted_grade]", grade))
        if comment is not None:
            if type(comment) is not str or not comment.strip():
                raise CanvasProtocolError("评论内容不正确。")
            data.append(("comment[text_comment]", comment))
        if not data:
            raise CanvasProtocolError("评分和评论不能同时为空。")
        return self.update_user_submission(
            course_id, assignment_id, student_id, data
        )

    def comment_submission(
        self,
        course_id: int | str,
        assignment_id: int | str,
        student_id: int | str,
        comment: str,
    ) -> dict[str, Any]:
        if type(comment) is not str or not comment.strip():
            raise CanvasProtocolError("评论内容不正确。")
        return self.update_user_submission(
            course_id, assignment_id, student_id, [("comment[text_comment]", comment)]
        )

    def submission(self, course_id: int | str, assignment_id: int | str) -> dict[str, Any]:
        return self._get_object(
            f"/api/v1/courses/{course_id}/assignments/{assignment_id}/submissions/self"
        )

    get_submission = submission

    def request_submission_file_upload(
        self,
        course_id: int | str,
        assignment_id: int | str,
        file_path: str | Path,
        *,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        path = Path(file_path)
        if not path.is_file():
            raise CanvasError(f"待上传文件不存在：{path.name}")
        payload = {
            "name": path.name,
            "size": str(path.stat().st_size),
            "content_type": content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        }
        response = self._request(
            "POST",
            f"/api/v1/courses/{course_id}/assignments/{assignment_id}/submissions/self/files",
            data=payload,
        )
        return self._json(response, dict)

    def upload_file(self, upload: Mapping[str, Any], file_path: str | Path) -> dict[str, Any]:
        """Upload bytes to Canvas' returned URL without forwarding bearer auth."""
        upload_url = str(upload.get("upload_url") or "")
        try:
            parsed = urlparse(upload_url)
            _ = parsed.port  # 越界或非数字端口在访问 .port 时才抛 ValueError
            unsafe = (
                parsed.scheme != "https"
                or not parsed.netloc
                or parsed.username is not None
                or parsed.password is not None
            )
        except ValueError as exc:
            # IPv6 括号不闭合（[::1）、越界端口（:99999）等畸形地址在此收敛。
            raise CanvasProtocolError("Canvas 返回了无效的文件上传地址。") from exc
        if unsafe:
            raise CanvasProtocolError("Canvas 返回了不安全的文件上传地址。")
        upload_params = upload.get("upload_params") or {}
        if not isinstance(upload_params, Mapping):
            raise CanvasProtocolError("Canvas 文件上传参数格式无效。")
        path = Path(file_path)
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        # Build through the injected client so MockTransport remains testable, then
        # explicitly strip all Canvas credentials before sending cross-origin.
        with path.open("rb") as stream:
            try:
                request = self._client.build_request(
                    "POST", upload_url, data=dict(upload_params), files={"file": (path.name, stream, content_type)}
                )
            except (ValueError, httpx.InvalidURL) as exc:
                # 控制字符（\x7f）触发 InvalidURL，畸形 IDNA（xn--）触发 IDNAError（ValueError 子类）。
                raise CanvasProtocolError("Canvas 返回了无效的文件上传地址。") from exc
            request.headers.pop("Authorization", None)
            request.headers.pop("Cookie", None)
            request.headers.pop("Proxy-Authorization", None)
            try:
                response = self._client.send(request, follow_redirects=False)
            except (httpx.InvalidURL, ValueError) as exc:
                # 发送期 IDNA/URL 编码失败（InvalidURL 直接继承 Exception，IDNAError 属 ValueError）。
                raise CanvasProtocolError("Canvas 返回了无效的文件上传地址。") from exc
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPError) as exc:
                raise CanvasNetworkError("Canvas 文件上传失败。") from exc
        for _ in range(5):
            if not response.is_redirect:
                break
            location = response.headers.get("location")
            if not location:
                raise CanvasProtocolError("Canvas 文件上传重定向缺少 Location。")
            target = str(response.url.join(location))
            # Resolve relative redirects against the upload response origin first.
            # A relative redirect on an upload host must never be reinterpreted as
            # a Canvas URL and receive the bearer token.
            self._assert_same_origin(target)
            response = self._request("GET", target, allow_redirect=True)
        else:
            raise CanvasProtocolError("Canvas 文件上传重定向次数超过安全上限。")
        if response.is_redirect:
            raise CanvasProtocolError("Canvas 文件上传重定向次数超过安全上限。")
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise CanvasError(f"Canvas 文件上传返回 HTTP {response.status_code}。") from exc
        return self._json(response, dict)

    upload_submission_file = upload_file

    def submit_assignment(
        self,
        course_id: int | str,
        assignment_id: int | str,
        submission_type: str,
        *,
        body: str | None = None,
        url: str | None = None,
        file_ids: Iterable[int | str] | None = None,
        comment: str | None = None,
    ) -> dict[str, Any]:
        data: list[tuple[str, str]] = [("submission[submission_type]", submission_type)]
        if body is not None:
            data.append(("submission[body]", body))
        if url is not None:
            data.append(("submission[url]", url))
        for file_id in file_ids or ():
            data.append(("submission[file_ids][]", str(file_id)))
        if comment:
            data.append(("comment[text_comment]", comment))
        response = self._request(
            "POST",
            f"/api/v1/courses/{course_id}/assignments/{assignment_id}/submissions",
            content=urlencode(data).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            uncertain_on_error=True,
        )
        return self._write_json(response)
