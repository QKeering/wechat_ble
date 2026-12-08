"""Execute real auth functions against NOT NULL/UNIQUE OpenID constraints."""
import ast
import sqlite3
import unittest
from pathlib import Path


class OpenIdPlaceholderTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.create_function('concat', 2, lambda a, b: str(a) + str(b))
        self.db.create_function('now', 0, lambda: 'now')
        self.db.executescript('''
            CREATE TABLE app_user (id INTEGER PRIMARY KEY, phone TEXT,
                open_id TEXT NOT NULL UNIQUE, update_time TEXT);
            INSERT INTO app_user VALUES (34, 'old-phone', 'verified-openid', 'before');
            INSERT INTO app_user VALUES (133, 'new-phone', 'qkeer_133', 'before');
            CREATE TABLE health (user_id INTEGER, value INTEGER);
            INSERT INTO health VALUES (34, 78);
            CREATE TABLE device (user_id INTEGER, mac TEXT);
            INSERT INTO device VALUES (34, 'test-device');
        ''')
        tree = ast.parse(Path('app/services/app_auth.py').read_text(encoding='utf-8-sig'))
        names = {'bind_open_id', 'login_by_wechat_identity', 'login_by_phone'}
        fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        for fn in fns:
            fn.returns = None
            for arg in fn.args.args:
                arg.annotation = None
        def by_phone(db, phone):
            row = db.execute('SELECT id, phone FROM app_user WHERE phone=?', (phone,)).fetchone()
            return {'id': row[0], 'phone': row[1]} if row else None
        def create(db, open_id, phone, commit):
            db.execute('INSERT INTO app_user(id, phone, open_id) VALUES(200, ?, ?)', (phone, open_id))
            return {'id': 200, 'phone': phone}
        self.ns = {'text': lambda sql: sql, 'AppAuthError': ValueError,
            'ensure_account_active': lambda user: None,
            'is_review_login_phone': lambda phone: False,
            'is_review_login': lambda phone, code: False,
            'constant_time_equals': lambda a, b: str(a or '') == str(b or ''),
            'user_by_phone': by_phone, 'user_by_open_id': lambda *a: None,
            'user_by_id': lambda db, uid: {'id': uid}, 'create_user': create,
            'record_login': lambda *a: None, 'create_token': lambda redis, user: user['id'],
            'PHONE_CODE_KEY': 'code:'}
        exec(compile(ast.Module(body=fns, type_ignores=[]), '<auth>', 'exec'), self.ns)

    def test_existing_account_and_repeat_preserve_data(self):
        for _ in range(2):
            self.assertEqual(self.ns['login_by_wechat_identity'](
                self.db, None, 'verified-openid', 'new-phone'), 133)
        self.assertEqual(self.db.execute('SELECT id, open_id FROM app_user ORDER BY id').fetchall(),
                         [(34, 'qkeer_34'), (133, 'verified-openid')])
        self.assertEqual(self.db.execute('SELECT * FROM health').fetchall(), [(34, 78)])
        self.assertEqual(self.db.execute('SELECT * FROM device').fetchall(), [(34, 'test-device')])

    def test_new_wechat_account(self):
        self.assertEqual(self.ns['login_by_wechat_identity'](
            self.db, None, 'verified-openid', 'brand-new-phone'), 200)
        self.assertEqual(self.db.execute('SELECT open_id FROM app_user WHERE id=34').fetchone()[0], 'qkeer_34')

    def test_new_phone_account(self):
        class Redis:
            def get(self, key): return '1234'
            def delete(self, key): pass
        self.assertEqual(self.ns['login_by_phone'](
            self.db, Redis(), 'brand-new-phone', '1234', 'verified-openid'), 200)
        self.assertEqual(self.db.execute('SELECT open_id FROM app_user WHERE id=34').fetchone()[0], 'qkeer_34')

    def test_failed_target_update_can_roll_back_detach(self):
        self.db.executescript('''CREATE TRIGGER reject_target BEFORE UPDATE ON app_user
            WHEN NEW.id=133 BEGIN SELECT RAISE(ABORT, 'test failure'); END;''')
        with self.assertRaises(sqlite3.IntegrityError):
            self.ns['bind_open_id'](self.db, 133, 'verified-openid')
        self.db.rollback()
        self.assertEqual(self.db.execute('SELECT open_id FROM app_user WHERE id=34').fetchone()[0], 'verified-openid')


if __name__ == '__main__':
    unittest.main()
