import json
import unittest
from unittest.mock import Mock
import httpx
from sjtu_learning_assistant.cloud_storage import SJTUCloudPanProvider, CloudAuthError, CloudRemoteApiError, CloudNetworkError
from sjtu_learning_assistant.cloud_drive_service import CloudDriveService, CloudDriveError

class DriveSharingTests(unittest.TestCase):
    def make(self, failure=None):
        self.requests=[]
        self.row=dict(id=123,code='public-share-code',name='讲义.pdf',expireTime='2026-12-09',extractionCode='AB12')
        def handler(request):
            self.requests.append(request)
            path=request.url.path
            if '/space/1/personal' in path:return httpx.Response(200,json=dict(accessToken='private-space-token',libraryId='library',spaceId='space',expiresIn=3600))
            if path.endswith('/organization'):return httpx.Response(200,json=[dict(id=1,libraryId='library',isLastSignedIn=True)])
            if '/file/' in path:return httpx.Response(200,json=dict(name='讲义.pdf',type='file'))
            if '/directory/' in path:return httpx.Response(200,json=dict(name='资料' if path.endswith('/资料') else '讲义.pdf',type='dir' if path.endswith('/资料') else 'file'))
            if path.endswith('/share/1/list'):return httpx.Response(200,json=dict(totalNum=1,contents=[self.row],extra='private-space-token'))
            if path.endswith('/share/1/delete'):return httpx.Response(204)
            if path.endswith('/share/1/'):
                if failure:return failure(request)
                return httpx.Response(200,json=self.row)
            raise AssertionError(path)
        return SJTUCloudPanProvider('private-user-token',client=httpx.Client(transport=httpx.MockTransport(handler)))
    def test_file_folder_and_permissions_roundtrip(self):
        provider=self.make()
        result=provider.create_share([(('资料',),True),(('讲义.pdf',),False)],expiry_days=7,extraction_code='AB12',can_save=True)
        sent=next(r for r in self.requests if r.url.path.endswith('/share/1/'))
        body=json.loads(sent.content)
        self.assertEqual(['dir','file'],[i['type'] for i in body['directoryInfoList']])
        self.assertEqual('space',body['directoryInfoList'][0]['spaceId'])
        self.assertTrue(body['canSaveToNetDisc']);self.assertEqual('AB12',body['extractionCode'])
        self.assertTrue(result['verified']);self.assertEqual('https://pan.sjtu.edu.cn/web/share/public-share-code',result['url'])
        self.assertNotIn('private-',json.dumps(result))
    def test_permanent_uses_native_flag_and_server_readback(self):
        from datetime import datetime
        provider=self.make();self.row['isPermanent']=True
        result=provider.create_share([(('资料',),True)],expiry_days=0,can_save=True,extraction_code='')
        body=json.loads(next(r for r in self.requests if r.url.path.endswith('/share/1/')).content)
        self.assertTrue(body['isPermanent']);self.assertFalse(body['canModify'])
        self.assertLessEqual(int(body['expireTime'][:4]),datetime.now().year+1)
        self.assertNotIn('extractionCode',body)
        self.assertTrue(result['permanent']);self.assertTrue(result['verified'])
    def test_finite_share_has_explicit_false_permanent_flag(self):
        provider=self.make();provider.create_share([(('资料',),True)],expiry_days=30)
        body=json.loads(next(r for r in self.requests if r.url.path.endswith('/share/1/')).content)
        self.assertFalse(body['isPermanent'])
    def test_server_permanence_is_not_assumed_from_request(self):
        provider=self.make()
        result=provider.create_share([(('资料',),True)],expiry_days=0)
        self.assertFalse(result['permanent']);self.assertFalse(result['verified'])
        self.assertTrue(result['verification_pending'])
    def test_list_contains_only_share_metadata(self):
        provider=self.make();page=provider.list_shares()
        self.assertEqual(1,page['total']);self.assertNotIn('private-',json.dumps(page))
        self.assertEqual(20,page['page_size'])
    def test_cancel_only_specified_id(self):
        provider=self.make();self.assertTrue(provider.delete_share('123')['revoked'])
        sent=next(r for r in self.requests if r.url.path.endswith('/delete'))
        self.assertEqual(['123'],json.loads(sent.content))
    def test_invalid_input_does_not_request(self):
        cases = [
            ([], {}),
            ([(('资料',), True), (('资料','文件.txt'), False)], {}),
            ([(('..',), False)], {}),
            ([(('a',), False)], dict(expiry_days=True)),
            ([(('a',), False)], dict(extraction_code='x')),
            ([(('a',), False)], dict(can_download='false')),
        ]
        for entries, options in cases:
            provider=self.make()
            with self.assertRaises(ValueError):provider.create_share(entries,**options)
            self.assertEqual([],self.requests)
    def test_kind_change_prevents_share_post(self):
        provider=self.make()
        with self.assertRaises(ValueError):provider.create_share([(('讲义.pdf',),True)])
        self.assertFalse(any(r.url.path.endswith('/share/1/') for r in self.requests))
    def test_post_is_not_retried_on_timeout(self):
        provider=self.make(lambda request: (_ for _ in ()).throw(httpx.ReadTimeout('private-user-token',request=request)))
        with self.assertRaises(CloudNetworkError) as caught:provider.create_share([(('讲义.pdf',),False)])
        self.assertNotIn('private-',str(caught.exception))
        self.assertEqual(1,sum(r.url.path.endswith('/share/1/') for r in self.requests))
    def test_malformed_creation_is_uncertain(self):
        provider=self.make(lambda request:httpx.Response(200,json=dict(id=123,code='https://evil.test/?token=x')))
        with self.assertRaises(CloudNetworkError):provider.create_share([(('讲义.pdf',),False)])
        self.assertEqual(1,sum(r.url.path.endswith('/share/1/') for r in self.requests))
    def test_verification_failure_retains_created_link(self):
        provider=self.make();provider.list_shares=Mock(side_effect=CloudAuthError('expired'))
        result=provider.create_share([(('讲义.pdf',),False)])
        self.assertFalse(result['verified']);self.assertTrue(result['verification_pending']);self.assertIn('/web/share/',result['url'])
    def test_validation_service_does_not_load_provider(self):
        getter=Mock();service=CloudDriveService(getter)
        with self.assertRaises(CloudDriveError):service.create_share([(('x',),False)],extraction_code='!')
        with self.assertRaises(CloudDriveError):service.delete_share('../bad')
        getter.assert_not_called()
    def test_server_error_does_not_expose_credentials(self):
        provider=self.make(lambda request:httpx.Response(403,json=dict(message='private-user-token')))
        with self.assertRaises(CloudAuthError) as caught:provider.create_share([(('讲义.pdf',),False)])
        self.assertNotIn('private-',str(caught.exception))
