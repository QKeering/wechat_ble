import unittest,json,asyncio
from unittest.mock import patch
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from app.services import app_auth as auth

class RedisFake:
    def __init__(self):self.values={}
    def get(self,key):return self.values.get(key)
    def setex(self,key,ttl,value):self.values[key]=value
    def delete(self,key):self.values.pop(key,None)

class AccountCancellationTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False});self.db=Session(self.engine);self.redis=RedisFake()
        self.db.execute(text('CREATE TABLE app_user(id INTEGER PRIMARY KEY,phone TEXT,open_id TEXT,status INTEGER,del_flag INTEGER,update_time TEXT)'))
        self.db.execute(text("INSERT INTO app_user VALUES(1,'13800000001','wx-one',0,0,'old'),(2,'13800000002','wx-two',0,0,'old')"))
        self.db.execute(text('CREATE TABLE health_raw(id INTEGER,user_id INTEGER,value INTEGER)'))
        self.db.execute(text('INSERT INTO health_raw VALUES(10,1,70)'));self.db.commit()
    def tearDown(self):self.db.close();self.engine.dispose()
    def test_cancel_preserves_user_and_health_data_and_is_idempotent(self):
        from app.api.app import cancel_current_account
        result=cancel_current_account({'id':1},self.db)
        self.assertEqual(result['msg'],'账号已注销')
        self.assertTrue(result['data']['dataRetained'])
        auth.cancel_account(self.db,1)
        user=auth.user_by_id(self.db,1)
        self.assertEqual(user['status'],2);self.assertEqual(user['phone'],'13800000001')
        self.assertEqual(user['openId'],'wx-one');self.assertEqual(user['delFlag'],0)
        self.assertEqual(auth.user_by_id(self.db,2)['status'],0)
        self.assertEqual(self.db.execute(text('SELECT count(*) FROM health_raw WHERE user_id=1')).scalar(),1)
    def test_all_existing_app_and_h5_sessions_rejected(self):
        import jwt
        from app.core.config import settings
        user=auth.user_by_id(self.db,1)
        tokens=[auth.create_token(self.redis,user),auth.create_token(self.redis,user)]
        h5=jwt.encode({'app_login_user_key':'h5-existing','sub':'1','tokenType':'qkeer-h5'},settings.token_secret,algorithm='HS512')
        self.redis.setex(auth.LOGIN_TOKEN_KEY+'h5-existing',1800,'{}');tokens.append(h5)
        auth.cancel_account(self.db,1)
        for token in tokens:
            with self.assertRaises(auth.AccountCancelledError):auth.current_user(self.db,self.redis,token)
    def test_login_by_openid_rejected_without_re_registration(self):
        auth.cancel_account(self.db,1)
        with patch.object(auth,'create_user',side_effect=AssertionError('must not recreate')),patch.object(auth,'record_login',side_effect=AssertionError('must not log in')):
            with self.assertRaises(auth.AccountCancelledError):auth.login_by_open_id(self.db,self.redis,'wx-one')
    def test_phone_and_wechat_rebinding_cannot_bypass_cancellation(self):
        auth.cancel_account(self.db,1)
        for phone,openid in [('13800000001','wx-one'),('13800000002','wx-one'),('13800000001','new-openid')]:
            self.redis.setex(auth.PHONE_CODE_KEY+phone,60,'123456')
            with self.assertRaises(auth.AccountCancelledError):auth.login_by_phone(self.db,self.redis,phone,'123456',openid)
            with self.assertRaises(auth.AccountCancelledError):auth.login_by_wechat_identity(self.db,self.redis,openid,phone)
        self.assertEqual(auth.user_by_id(self.db,1)['openId'],'wx-one')
        self.assertEqual(auth.user_by_id(self.db,2)['openId'],'wx-two')
    def test_pending_h5_ticket_and_direct_token_issuance_rejected(self):
        auth.cancel_account(self.db,1)
        self.redis.setex(auth.H5_TICKET_KEY+'pending',60,json.dumps({'userId':1}))
        with self.assertRaises(auth.AccountCancelledError):auth.exchange_h5_ticket(self.db,self.redis,'pending')
        with self.assertRaises(auth.AccountCancelledError):auth.create_token(self.redis,auth.user_by_id(self.db,1))
    def test_other_account_can_still_login(self):
        auth.cancel_account(self.db,1)
        with patch.object(auth,'record_login'):
            token=auth.login_by_open_id(self.db,self.redis,'wx-two')
        self.assertEqual(auth.current_user(self.db,self.redis,token)['id'],2)
    def test_login_routes_return_stable_cancelled_contract(self):
        from app.api.app import wx_login,phone_login
        from types import SimpleNamespace
        class Request:
            client=SimpleNamespace(host='127.0.0.1')
            async def json(self):return {'phone':'13800000001','code':'123456'}
        auth.cancel_account(self.db,1)
        with patch('app.api.app.wechat_open_id',return_value='wx-one'):
            response=wx_login('test-code',Request(),self.db,self.redis)
        self.redis.setex(auth.PHONE_CODE_KEY+'13800000001',60,'123456')
        responses=[response,asyncio.run(phone_login(Request(),self.db,self.redis))]
        for response in responses:
            self.assertEqual(response['code'],410)
            self.assertEqual(response['msg'],'账号已注销')
            self.assertEqual(response['errorCode'],'ACCOUNT_CANCELLED')
    def test_endpoint_has_no_user_id_input(self):
        import inspect
        from app.api.app import cancel_current_account
        self.assertEqual(list(inspect.signature(cancel_current_account).parameters),['user','db'])

    def test_http_dependency_blocks_old_token_and_unauthenticated_cancel(self):
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse
        from fastapi.testclient import TestClient
        from app.api.app import app_user,cancel_current_account
        from app.db.session import get_db
        from app.db.redis import get_redis
        application=FastAPI()
        application.post('/app/user/cancelAccount')(cancel_current_account)
        application.get('/app/user/info')(lambda user=__import__('fastapi').Depends(app_user):user)
        @application.exception_handler(auth.AppAuthError)
        async def on_auth_error(request,exc):return JSONResponse(auth.auth_error_response(exc,default_code=401))
        application.dependency_overrides[get_db]=lambda:self.db
        application.dependency_overrides[get_redis]=lambda:self.redis
        token=auth.create_token(self.redis,auth.user_by_id(self.db,1))
        with TestClient(application) as client:
            self.assertEqual(client.post('/app/user/cancelAccount').json()['code'],401)
            self.assertEqual(auth.user_by_id(self.db,1)['status'],0)
            response=client.post('/app/user/cancelAccount',headers={'Authorization':token},json={'userId':2})
            self.assertEqual(response.json()['msg'],'账号已注销')
            self.assertEqual(auth.user_by_id(self.db,2)['status'],0)
            self.assertEqual(client.get('/app/user/info',headers={'Authorization':token}).json()['errorCode'],'ACCOUNT_CANCELLED')
            self.assertEqual(client.post('/app/user/cancelAccount',headers={'Authorization':token}).json()['code'],410)

if __name__=='__main__':unittest.main()
