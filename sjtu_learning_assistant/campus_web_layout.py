"""引导内官方网页的宽度适配与明确的 Canvas 设置定位。"""
from __future__ import annotations
import math


def clipped_scaled_rect(rect, viewport, client_width, client_height):
    """将DOM矩形换算并裁剪到实际原生客户区；离屏或零尺寸时隐藏。"""
    if not isinstance(rect, dict) or any(key not in rect for key in ('x','y','width','height')):
        return None
    if viewport is not None and (not isinstance(viewport, dict) or any(key not in viewport for key in ('width','height'))):
        return None
    values = [rect[key] for key in ('x', 'y', 'width', 'height')]
    dimensions = [client_width, client_height]
    if viewport is not None: dimensions += [viewport['width'], viewport['height']]
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values + dimensions):
        return None
    if any(value <= 0 for value in dimensions) or rect['width'] <= 0 or rect['height'] <= 0:
        return None
    sx = client_width / viewport['width'] if viewport else 1
    sy = client_height / viewport['height'] if viewport else 1
    left = max(0, rect['x'] * sx); top = max(0, rect['y'] * sy)
    right = min(client_width, (rect['x'] + rect['width']) * sx)
    bottom = min(client_height, (rect['y'] + rect['height']) * sy)
    if right <= left or bottom <= top: return None
    return left, top, right - left, bottom - top


def fit_page_zoom(width: float, reference_width: float = 1060) -> float:
    """只按宽度缩放；网页继续使用自己的纵向滚动。"""
    if not math.isfinite(width) or not math.isfinite(reference_width):
        raise ValueError('网页适配尺寸无效')
    if width <= 0 or reference_width <= 0:
        raise ValueError('网页适配尺寸无效')
    return min(1.0, max(.25, width / max(1060, reference_width)))


def fit_page_surface(width, reference_width=1060):
    """保留原生缩放下限；最低比例仍放不下时提供横向滚动。"""
    zoom = fit_page_zoom(width, reference_width)
    document_width = max(width, math.ceil(max(1060, reference_width) * zoom))
    return zoom, document_width, document_width > width + .5


OFFICIAL_PAGE_WIDTH_SCRIPT = "Math.max(document.documentElement.scrollWidth, document.body?.scrollWidth || 0, innerWidth)"


CANVAS_ACCESS_SECTION_SCRIPT = """(() => {
  if (location.hostname !== 'oc.sjtu.edu.cn' || location.pathname !== '/profile/settings' || location.hash !== '#access_tokens_holder') return false;
  const button = document.querySelector('.add_access_token_link');
  if (!button) return false;
  button.scrollIntoView({block: 'center', behavior: 'instant'});
  button.focus({preventScroll: true});
  return true;
})()"""
