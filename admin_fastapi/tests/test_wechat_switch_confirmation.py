import ast
import asyncio
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4


class WechatSwitchTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(Path('app/api/app.py').read_text(encoding='utf-8-sig'))
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'wechat_login')
        fn.decorator_list = []
        fn.args.defaults = []
        for arg in fn.args.args:
            arg.annotation = None
        self.old = {'id': 34, 'phone': '13800006736'}
        self.auth = SimpleNamespace(AppAuthError=ValueError, uuid4=uuid4,
            user_by_open_id=Mock(side_effect=lambda *args: self.old),
            user_by_phone=Mock(return_value={'id': 99}),
            is_shadow_phone=lambda p: False, login_by_wechat_identity=Mock(return_value='new-token'))
        self.saved = {}
        self.redis = SimpleNamespace(setex=lambda k, ttl, v: self.saved.update({k: v}),
            eval=lambda script, count, k: self.saved.pop(k, None))
        ns = {'app_auth': self.auth, 'json': json, 'wechat_open_id': lambda c: 'verified-openid',
            'wechat_phone_number': lambda c: '13800002019', 'request_ip': lambda r: 'test',
            'success': lambda data, *args: {'data': data}, 'error': lambda msg: {'error': msg}}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), '<login>', 'exec'), ns)
        self.login = ns['wechat_login']

    def call(self, payload):
        async def body(): return payload
        return asyncio.run(self.login(SimpleNamespace(json=body), object(), self.redis))

    def test_confirmation_then_single_use(self):
        result = self.call({'openIdCode': 'code', 'phoneCode': 'phone'})['data']
        self.assertTrue(result['requiresConfirmation'])
        self.auth.login_by_wechat_identity.assert_not_called()
        response = self.call({'switchTicket': result['switchTicket'], 'confirmSwitch': True, 'phone': 'attacker'})
        self.assertEqual(response['data']['token'], 'new-token')
        self.assertEqual(self.auth.login_by_wechat_identity.call_args.args[2:4], ('verified-openid', '13800002019'))
        self.assertIn('error', self.call({'switchTicket': result['switchTicket'], 'confirmSwitch': True}))

    def test_same_phone_no_confirmation(self):
        self.old['phone'] = '13800002019'
        self.assertEqual(self.call({'phoneCode': 'phone'})['data']['token'], 'new-token')

    def test_changed_identity_rejected(self):
        ticket = self.call({'phoneCode': 'phone'})['data']['switchTicket']
        self.old = {'id': 88, 'phone': '13800006736'}
        self.assertIn('error', self.call({'switchTicket': ticket, 'confirmSwitch': True}))
        self.auth.login_by_wechat_identity.assert_not_called()


if __name__ == '__main__': unittest.main()
