import unittest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.services import activity_lottery as lottery

class LotteryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        lottery.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.db.execute(lottery.campaigns.insert().values(id='demo', title='抽奖', state='published',
            start_time='2020-01-01T00:00:00+08:00', end_time='2099-01-01T00:00:00+08:00',
            redeem_end='2099-02-01T00:00:00+08:00', audience='all'))
        self.db.execute(lottery.prizes.insert().values(id='p1', activity_id='demo', name='1500元券',
            amount_yuan=1500, initial_stock=1, remaining=1))
        self.db.commit()
    def tearDown(self):
        self.db.close()
        self.engine.dispose()
    def test_retry_returns_same_order_and_deducts_once(self):
        first = lottery.draw(self.db, 'demo', 1)
        second = lottery.draw(self.db, 'demo', 1)
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(self.db.execute(select(lottery.prizes.c.remaining)).scalar_one(), 0)
        with self.assertRaises(HTTPException): lottery.draw(self.db, 'demo', 2)
    def test_redemption_once(self):
        order = lottery.draw(self.db, 'demo', 1)
        self.assertEqual(lottery.redeem(self.db, order['code'], 'staff1')['state'], 'redeemed')
        with self.assertRaises(HTTPException): lottery.redeem(self.db, order['code'], 'staff2')
    def test_target_permission(self):
        self.db.execute(lottery.campaigns.update().values(audience='targeted'))
        self.db.commit()
        with self.assertRaises(HTTPException): lottery.draw(self.db, 'demo', 1)

    def test_manual_end_blocks_new_draw_but_preserves_existing_claim(self):
        order = lottery.draw(self.db, 'demo', 1)
        self.db.execute(lottery.campaigns.update().values(state='withdrawn', end_time=None, redeem_end=None))
        self.db.commit()
        self.assertEqual(lottery.draw(self.db, 'demo', 1)['id'], order['id'])
        with self.assertRaises(HTTPException): lottery.draw(self.db, 'demo', 2)
        self.assertEqual(lottery.redeem(self.db, order['code'], 'staff')['state'], 'redeemed')

    def test_exact_pool_exhaustion_no_oversell(self):
        self.db.execute(lottery.prizes.delete())
        pool=[(1500,4),(1600,6),(1700,12),(1800,20),(1900,120),(2000,120),(2100,20)]
        for amount,count in pool:self.db.execute(lottery.prizes.insert().values(id=str(amount),activity_id='demo',name=str(amount),amount_yuan=amount,initial_stock=count,remaining=count))
        self.db.commit()
        from collections import Counter
        result=Counter(lottery.draw(self.db,'demo',owner)['amount_yuan'] for owner in range(1,303))
        self.assertEqual(result,dict(pool))
        self.assertEqual(self.db.execute(select(lottery.campaigns.c.state)).scalar_one(),'ended')
        with self.assertRaises(HTTPException):lottery.draw(self.db,'demo',303)

if __name__ == '__main__': unittest.main()
