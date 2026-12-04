import unittest
from unittest.mock import patch
from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import Session
from app.services import family, family_invite_scope as scope


class InviteScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        @event.listens_for(self.engine, 'connect')
        def sqlite_now(connection, record):
            connection.create_function('now', 0, lambda: '2026-11-05 12:00:00')
        self.db = Session(self.engine)
        self.db.execute(text("create table device(id integer primary key,user_id integer,del_flag integer,mac text,update_time text,create_time text)"))
        self.db.execute(text("insert into device values(1,4,0,'test','2026','2026')"))
        self.db.execute(text('''create table family_invite(id integer primary key,invite_code text,inviter_user_id integer,
        invitee_user_id integer,elder_user_id integer,elder_profile_id integer,relation_id integer,invite_type integer,
        target_phone text,status integer,expire_time text,accept_time text)'''))
        self.db.commit()

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def create(self, values=None):
        payload = {'inviteType': 1}
        if values is not None:
            payload.update(scopeProtocol=scope.PROTOCOL, permissionScope=values)
        with patch.object(family, '_new_invite_code', return_value='TEST1234'):
            return family.create_invite(self.db, 4, payload)

    def test_partial_selection_defaults_missing_projects_to_false(self):
        result = self.create({'sleep': True})
        expected = {key: key == 'sleep' for key in scope.KEYS}
        self.assertEqual(result['permissionScope'], expected)
        self.assertEqual(scope.read(self.db, 'TEST1234'), expected)
        with patch.object(family.app_auth, 'user_by_id', return_value={'nickName': 'test'}):
            preview = family.get_invite_preview(self.db, 'TEST1234', 6)
        self.assertEqual(preview['permissionScope'], expected)
        self.assertIn('睡眠数据', preview['permissionSummary'])
        self.assertNotIn('生命体征', preview['permissionSummary'])

    def test_accept_uses_exact_saved_scope_for_relation(self):
        result = self.create({'sleep': True, 'vitalSigns': False})
        with patch.object(family, 'create_relation', return_value=123) as create_relation, patch.object(family, '_ensure_member_for_relation'):
            accepted = family.handle_invite(self.db, 6, 'TEST1234', True)
        self.assertEqual(accepted['relationId'], 123)
        self.assertEqual(create_relation.call_args.kwargs['permission_scope'], result['permissionScope'])
        self.assertEqual(self.db.execute(text('select status from family_invite')).scalar(), 1)

    def test_empty_scope_stays_all_false_after_accept(self):
        self.create({})
        with patch.object(family, 'create_relation', return_value=123) as create_relation, patch.object(family, '_ensure_member_for_relation'):
            family.handle_invite(self.db, 6, 'TEST1234', True)
        self.assertFalse(any(create_relation.call_args.kwargs['permission_scope'].values()))

    def test_legacy_invite_has_no_new_scope_or_new_table_requirement(self):
        self.create()
        self.assertIsNone(scope.read(self.db, 'TEST1234'))
        with patch.object(family, 'create_relation', return_value=123) as create_relation, patch.object(family, '_ensure_member_for_relation'):
            family.handle_invite(self.db, 6, 'TEST1234', True)
        self.assertIsNone(create_relation.call_args.kwargs['permission_scope'])

    def test_invalid_or_foreign_scopes_are_rejected_before_invite_write(self):
        for extra in [{'permissionScope': {'sleep': 'true'}}, {'permissionScope': {'unknown': True}},
                      {'permissionScope': {'sleep': True}, 'scopeProtocol': 'old'},
                      {'relationId': 88}, {'elderUserId': 6}, {'invite_type': 2}]:
            payload = {'scopeProtocol': scope.PROTOCOL, 'permissionScope': {'sleep': True}, **extra}
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                family.create_invite(self.db, 4, payload)
        self.assertEqual(self.db.execute(text('select count(*) from family_invite')).scalar(), 0)

    def test_scope_write_failure_does_not_commit_invite(self):
        with patch.object(scope, 'save', side_effect=ValueError('write failed')):
            with self.assertRaises(ValueError):
                self.create({'sleep': True})
        self.db.rollback()
        self.assertEqual(self.db.execute(text('select count(*) from family_invite')).scalar(), 0)

    def test_inviter_cannot_accept_own_invite(self):
        self.create({'sleep': True})
        with self.assertRaises(ValueError):
            family.handle_invite(self.db, 4, 'TEST1234', True)

    def test_preview_disables_wrong_recipient_before_accept(self):
        self.create({'sleep': True})
        with patch.object(family.app_auth, 'user_by_id', return_value={'nickName': 'test'}), patch.object(family, '_assert_invite_target', side_effect=ValueError('该邀请仅限指定手机号接受')):
            preview = family.get_invite_preview(self.db, 'TEST1234', 6)
        self.assertFalse(preview['canAccept'])
        self.assertEqual(preview['disabledReason'], '该邀请仅限指定手机号接受')
