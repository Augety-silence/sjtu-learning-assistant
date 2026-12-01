"""课程资源拒绝与全局认证失败分开处理，不读取或记录凭据。"""
from .canvas_sync import CanvasCheckError, request_json
from .sync_diagnostics import diagnostic_stage, record_event


def can_skip_canvas_resource(client, error, course_id, resource):
    """401 后复核已用于同步的课程目录，避免要求 Token 新增 profile scope。"""
    metadata = {"resource": resource, "status_code": error.status_code}
    if str(course_id).isdigit():
        metadata["course_id"] = int(course_id)
    if error.status_code in (403, 404):
        record_event("canvas", "resource_access", "skipped", **metadata)
        return True
    if error.status_code != 401:
        return False
    try:
        with diagnostic_stage("canvas", "authorization_probe"):
            request_json(client, "/api/v1/courses", params=[("per_page", "1")])
    except CanvasCheckError as probe_error:
        scope = "global" if probe_error.status_code == 401 else "unconfirmed"
        record_event("canvas", "resource_access", "failed", authorization_scope=scope, **metadata)
        if scope == "global":
            raise CanvasCheckError(
                "Canvas 课程目录复核也返回 HTTP 401，当前凭据无法继续同步，请检查 Token。",
                status_code=401,
            ) from probe_error
        raise
    record_event("canvas", "resource_access", "skipped", authorization_scope="resource", **metadata)
    return True
