import unittest
from unittest.mock import patch
from starlette.requests import Request
from app.api.partner_ringfm import dashboard
from app.services.partner_openapi import PartnerAPIError
class RingFMTests(unittest.TestCase):
 def request(self,origin=False):return Request({'type':'http','headers':[(b'authorization',b'Bearer synthetic')]+([(b'origin',b'https://example.invalid')] if origin else [])})
 def test_mapped_identity_and_payload(self):
  with patch('app.api.partner_ringfm.identity.authenticate'),patch('app.api.partner_ringfm.access.authorize_health',return_value={'owner':42}) as auth,patch('app.api.partner_ringfm._proxy',return_value={'code':200,'data':{'research_index':12,'model_version':'synthetic','insufficient_reason':None}}) as proxy:
   response=dashboard(self.request(),'ts_synthetic',7,object())
   self.assertEqual(response.status_code,200);auth.assert_called_once();self.assertEqual(proxy.call_args.args,('/v1/me/ringfm/dashboard?days=7',42))
 def test_origin_rejected(self):
  with patch('app.api.partner_ringfm.identity.authenticate'),patch('app.api.partner_ringfm._proxy') as proxy:
   self.assertEqual(dashboard(self.request(True),'ts_test',7,object()).status_code,403);proxy.assert_not_called()
 def test_access_denied(self):
  with patch('app.api.partner_ringfm.identity.authenticate'),patch('app.api.partner_ringfm.access.authorize_health',side_effect=PartnerAPIError(403,'DENIED','denied')),patch('app.api.partner_ringfm._proxy') as proxy:
   self.assertEqual(dashboard(self.request(),'ts_test',7,object()).status_code,403);proxy.assert_not_called()
 def test_upstream_not_normal_empty(self):
  with patch('app.api.partner_ringfm.identity.authenticate'),patch('app.api.partner_ringfm.access.authorize_health',return_value={'owner':42}),patch('app.api.partner_ringfm._proxy',return_value={'code':503,'msg':'unavailable'}):
   self.assertEqual(dashboard(self.request(),'ts_test',30,object()).status_code,503)
if __name__=='__main__':unittest.main()
