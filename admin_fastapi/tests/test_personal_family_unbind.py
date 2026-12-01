"""Run the scoped SQL against SQLite, without booting the production application."""
import ast
import sqlite3
import unittest
from pathlib import Path


class PersonalFamilyUnbindTests(unittest.TestCase):
    def test_soft_unbind_releases_related_family_device_links_and_is_idempotent(self):
        source = Path('app/api/app.py').read_text(encoding='utf-8-sig')
        tree = ast.parse(source)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'release_personal_family_device_binding')
        namespace = {'Session': object, 'text': lambda value: value,
                     'FAMILY_DEVICE_MAC_NORM_SQL': "lower(replace(replace(coalesce(device_mac,''), ':', ''), '-', ''))"}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), '<unbind>', 'exec'), namespace)
        db = sqlite3.connect(':memory:')
        db.create_function('now', 0, lambda: '2026-09-07 22:30:00')
        db.execute('create table family_member_device(id integer, device_mac text, data_user_id integer, owner_user_id integer, status text, del_flag integer, update_time text)')
        db.executemany('insert into family_member_device values(?,?,?,?,?,?,null)', [
            (1, 'B0:06:02:25:12:5D', 34, 90, 'active', 0),
            (2, 'B0:06:02:25:12:5D', 90, 34, 'active', 0),
            (3, 'B0:05:F0:01:07:9E', 34, 34, 'active', 0),
            (4, 'B0:06:02:25:12:5D', 34, 34, 'replaced', 2),
        ])
        release = namespace['release_personal_family_device_binding']
        self.assertEqual(release(db, 'b0060225125d', 34), 2)
        self.assertEqual(release(db, 'b0060225125d', 34), 0)
        self.assertEqual(db.execute('select id,status,del_flag from family_member_device order by id').fetchall(),
                         [(1, 'unbound', 2), (2, 'unbound', 2), (3, 'active', 0), (4, 'replaced', 2)])
        db.close()


if __name__ == '__main__':
    unittest.main()
