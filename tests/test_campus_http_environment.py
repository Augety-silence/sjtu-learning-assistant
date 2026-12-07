"""以合成代理环境复核云端报告；不读取本机代理或凭据。"""
import os
from unittest.mock import patch

import pytest

from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.jaccount import JAccountService
from sjtu_learning_assistant.official_campus_queries import OfficialCampusQueries


@pytest.mark.parametrize('proxies', [{}, {'HTTP_PROXY': 'http://127.0.0.1:18080',
                                        'HTTPS_PROXY': 'http://127.0.0.1:18081'}])
def test_bare_ipv6_no_proxy_initializes_services_and_keeps_proxy_routing(tmp_path, proxies):
    environment = {**proxies, 'NO_PROXY': '::1,localhost,api.sjtu.edu.cn'}
    with patch.dict(os.environ, environment, clear=True):
        oauth = JAccountService(tmp_path, store=object())
        campus = CampusSSOService(tmp_path, store=object())
        query = OfficialCampusQueries(oauth=oauth, campus=campus)
        try:
            import httpx
            for client in (oauth.client, campus.client, query.client):
                direct = client._transport_for_url(httpx.URL('https://api.sjtu.edu.cn'))
                assert direct is client._transport
                assert client._transport_for_url(httpx.URL('http://[::1]')) is direct
                if proxies:
                    assert client._transport_for_url(httpx.URL('https://example.org')) is not direct
        finally:
            query.close()
            campus.close()
            oauth.client.close()
