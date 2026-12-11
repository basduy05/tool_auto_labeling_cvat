"""Public judge access must protect the UI and API, without affecting local servers."""
import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deployment.ace_auth import JudgeAccess


def client():
    app=FastAPI()
    @app.get('/health')
    def health():return {'status':'online'}
    @app.post('/upload')
    def upload():return {'accepted':True}
    return TestClient(JudgeAccess(app,'judge',hashlib.sha256(b'test-password-123').hexdigest()))


def test_ui_and_api_deny_missing_wrong_or_malformed_passwords():
    with client() as c:
        for path in ('/','/health','/m31/ace/ds'):
            response=c.get(path)
            assert response.status_code==401 and 'Basic' in response.headers['www-authenticate']
        assert c.get('/health',auth=('judge','wrong')).status_code==401
        assert c.get('/health',headers={'Authorization':'Basic !!!'}).status_code==401


def test_signed_in_root_redirects_and_same_origin_api_works():
    with client() as c:
        assert c.get('/',auth=('judge','test-password-123'),follow_redirects=False).headers['location']=='/m31/ace/app'
        assert c.get('/health',auth=('judge','test-password-123')).json()['status']=='online'
        assert c.post('/upload',auth=('judge','test-password-123'),headers={'Origin':'http://testserver'}).status_code==200


def test_cross_origin_cannot_read_data_or_write_with_cached_password():
    with client() as c:
        for method,path in [('GET','/health'),('POST','/upload')]:
            response=c.request(method,path,auth=('judge','test-password-123'),headers={'Origin':'https://unrelated.example'})
            assert response.status_code==403
