import pytest
from sjtu_learning_assistant.campus_web_layout import clipped_scaled_rect, fit_page_surface, fit_page_zoom, OFFICIAL_PAGE_WIDTH_SCRIPT

@pytest.mark.parametrize('width,reference,expected',[(1060,1060,1),(530,1060,.5),(1920,1060,1),(640,1280,.5),(10,1060,.25)])
def test_official_page_fits_available_width(width,reference,expected):
    assert fit_page_zoom(width,reference)==expected

@pytest.mark.parametrize('width,reference',[(0,1060),(-1,1060),(530,0),(float('nan'),1060),(530,float('inf'))])
def test_invalid_panel_dimensions_are_rejected(width,reference):
    with pytest.raises(ValueError):fit_page_zoom(width,reference)


def test_native_rect_clips_to_actual_client_area_after_css_scaling():
    assert clipped_scaled_rect(dict(x=800,y=700,width=400,height=200), dict(width=1000,height=800), 1200,800) == (960,700,240,100)
    assert clipped_scaled_rect(dict(x=1000,y=0,width=400,height=500), dict(width=1000,height=800),1200,800) is None
    assert clipped_scaled_rect(dict(x=10,y=10,width=0,height=100),None,1200,800) is None
    assert clipped_scaled_rect(dict(x=10,y=10,width=100,height=100),None,0,0) is None


@pytest.mark.parametrize('scale', [1, 1.5, 2])
def test_css_rect_uses_native_client_ratio_at_100_150_and_200_percent(scale):
    rect = dict(x=500,y=120,width=250,height=300)
    assert clipped_scaled_rect(rect,dict(width=800,height=600),800*scale,600*scale) == (
        500*scale,120*scale,250*scale,300*scale)


@pytest.mark.parametrize('rect,viewport', [
    (None,None), ({},None), (dict(x=0,y=0,width=100),None),
    (dict(x=0,y=0,width=100,height=100),{}),
    (dict(x=0,y=0,width=100,height=100),'invalid'),
    (dict(x=True,y=0,width=100,height=100),None),
    (dict(x=float('nan'),y=0,width=100,height=100),None),
])
def test_malformed_rect_or_viewport_hides_without_raising(rect,viewport):
    assert clipped_scaled_rect(rect,viewport,800,600) is None


def test_windows_native_selftest_has_three_ratio_cases_without_changing_os_dpi():
    from sjtu_learning_assistant.windows_campus_self_test import _scaled_mount_cases
    cases=list(_scaled_mount_cases(1440,960))
    assert [scale for scale,_,_ in cases]==[1,1.5,2]
    for scale,rect,viewport in cases:
        assert viewport==dict(width=1440/scale,height=960/scale)
        assert clipped_scaled_rect(rect,viewport,1440,960)==pytest.approx((792,144,576,624))


def test_narrow_login_surface_retains_horizontal_access_at_zoom_lower_limit():
    zoom, width, horizontal = fit_page_surface(200,1440)
    assert zoom == .25 and width == 360 and horizontal
    assert width / zoom >= 1440
    zoom, width, horizontal = fit_page_surface(400,1440)
    assert zoom == 400 / 1440 and width == 400 and not horizontal


def test_mac_authenticating_page_measures_real_width_and_ignores_stale_result():
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    from urllib.parse import urlsplit
    tree=ast.parse((Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='prepare_guided_page')
    namespace=dict(urlsplit=urlsplit,OFFICIAL_PAGE_WIDTH_SCRIPT=OFFICIAL_PAGE_WIDTH_SCRIPT)
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<native-mac-width-probe>','exec'),namespace)
    address=['https://jaccount.sjtu.edu.cn/jaccount/login']
    scripts=[]
    view=SimpleNamespace(URL=lambda:SimpleNamespace(absoluteString=lambda:address[0]),isLoading=lambda:False,
        evaluateJavaScript_inFrame_inContentWorld_completionHandler_=lambda source,frame,world,completed:scripts.append((source,completed)))
    scroll=SimpleNamespace(fit_content=True,frame=lambda:SimpleNamespace(size=object()),resizeSubviewsWithOldSize_=Mock())
    owner=SimpleNamespace(web=view,host_container=scroll,phase='authenticating',stopping=False,clearing=False,session_generation=0,automation_world=object())
    namespace['prepare_guided_page'](owner,view)
    assert scripts[0][0]==OFFICIAL_PAGE_WIDTH_SCRIPT
    scripts[0][1](1440,None)
    assert scroll.fit_reference_width==1440
    address[0]='https://libseat.sjtu.edu.cn/'
    scripts[0][1](1920,None)
    assert scroll.fit_reference_width==1440
