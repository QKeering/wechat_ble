import unittest
from app.services.xiaoqing_wechat import connection


class WechatConnectionTests(unittest.TestCase):
    def test_missing_configuration_does_not_offer_destination(self):
        value = connection('', '')
        self.assertEqual(value['state'], 'not_configured')
        self.assertEqual(value['url'], '')

    def test_customer_service_is_not_account_association_or_consent(self):
        value = connection('ww1234567890abcdef', 'https://work.weixin.qq.com/kfid/kfc_test123')
        self.assertEqual(value['state'], 'configured')
        self.assertEqual(value['accountAssociation'], 'not_verified')
        self.assertFalse(value['healthSharing'])
        self.assertEqual(value['subscription'], 'not_requested')

    def test_untrusted_destination_query_and_ticket_are_rejected(self):
        for url in ['https://work.weixin.qq.com.evil/kfid/x',
                    'https://work.weixin.qq.com/kfid/x?ticket=secret',
                    'https://work.weixin.qq.com/kfid/x#user=4',
                    'http://work.weixin.qq.com/kfid/x']:
            value = connection('ww1234567890abcdef', url)
            self.assertEqual(value['state'], 'not_configured')
            self.assertEqual(value['url'], '')
