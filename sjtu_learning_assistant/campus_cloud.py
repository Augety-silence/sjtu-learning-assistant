"""给现有云盘 provider 增加校园 SSO 凭据获取，不重写文件协议。"""
from .campus_sso import CampusSSOService, CampusSSOError
from .cloud_storage import SJTUCloudPanProvider, CloudAuthError


class CampusCloudPanProvider(SJTUCloudPanProvider):
    def __init__(self, *args, campus_sso=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._sso = campus_sso or CampusSSOService()
        self._owns_sso = campus_sso is None
        self._campus_mode = False

    def _token(self):
        try:
            if self._sso.has_login():
                token = self._sso.cloud_user_token()
                if token != self._user_token:
                    self.set_user_token(token, persist=False)
                self._campus_mode = True
                return token
        except CampusSSOError as error:
            raise CloudAuthError(str(error)) from None
        return super()._token()

    def _fetch_credentials(self, token):
        try:
            return super()._fetch_credentials(token)
        except CloudAuthError:
            if not self._campus_mode:
                raise
            try:
                fresh = self._sso.cloud_user_token(force=True)
                self.set_user_token(fresh, persist=False)
                return super()._fetch_credentials(fresh)
            except CampusSSOError as error:
                raise CloudAuthError(str(error)) from None

    def close(self):
        try:
            super().close()
        finally:
            if self._owns_sso:
                self._sso.close()
