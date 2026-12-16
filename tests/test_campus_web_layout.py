import pytest
from sjtu_learning_assistant.campus_web_layout import fit_page_zoom

@pytest.mark.parametrize('width,reference,expected',[(1060,1060,1),(530,1060,.5),(1920,1060,1),(640,1280,.5),(10,1060,.25)])
def test_official_page_fits_available_width(width,reference,expected):
    assert fit_page_zoom(width,reference)==expected

@pytest.mark.parametrize('width,reference',[(0,1060),(-1,1060),(530,0),(float('nan'),1060),(530,float('inf'))])
def test_invalid_panel_dimensions_are_rejected(width,reference):
    with pytest.raises(ValueError):fit_page_zoom(width,reference)
