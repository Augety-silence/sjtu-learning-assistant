"""引导内官方网页的宽度适配与明确的 Canvas 设置定位。"""
from __future__ import annotations
import math


def fit_page_zoom(width: float, reference_width: float = 1060) -> float:
    """只按宽度缩放；网页继续使用自己的纵向滚动。"""
    if not math.isfinite(width) or not math.isfinite(reference_width):
        raise ValueError('网页适配尺寸无效')
    if width <= 0 or reference_width <= 0:
        raise ValueError('网页适配尺寸无效')
    return min(1.0, max(.25, width / max(1060, reference_width)))


CANVAS_ACCESS_SECTION_SCRIPT = """(() => {
  if (location.hostname !== 'oc.sjtu.edu.cn' || location.pathname !== '/profile/settings' || location.hash !== '#access_tokens_holder') return false;
  const button = document.querySelector('.add_access_token_link');
  if (!button) return false;
  button.scrollIntoView({block: 'center', behavior: 'instant'});
  button.focus({preventScroll: true});
  return true;
})()"""
