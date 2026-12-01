import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services import ai_growth


class XiaoqingShortMemoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        self.db = Session(self.engine)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_memory_is_bounded_to_latest_six_turns(self):
        conversation_id = ai_growth.get_or_create_conversation(self.db, 11)
        for index in range(8):
            ai_growth.save_message(
                self.db, 11, f"问题{index}", f"回答{index}", "test", "test-model", "ok",
                conversation_id=conversation_id,
            )

        messages = ai_growth.recent_conversation_messages(self.db, 11, conversation_id, max_turns=6)

        self.assertEqual(len(messages), 12)
        self.assertEqual(messages[0]["content"], "问题2")
        self.assertEqual(messages[-1]["content"], "回答7")

    def test_foreign_conversation_starts_a_new_scope(self):
        first_user_conversation = ai_growth.get_or_create_conversation(self.db, 11)
        second_user_conversation = ai_growth.get_or_create_conversation(self.db, 22, first_user_conversation)

        self.assertNotEqual(first_user_conversation, second_user_conversation)
        self.assertEqual(
            ai_growth.recent_conversation_messages(self.db, 22, second_user_conversation), []
        )

    def test_same_user_can_resume_conversation(self):
        conversation_id = ai_growth.get_or_create_conversation(self.db, 11)
        ai_growth.save_message(
            self.db, 11, "上一问", "上一答", "test", "test-model", "ok",
            conversation_id=conversation_id,
        )

        resumed = ai_growth.get_or_create_conversation(self.db, 11, conversation_id)
        messages = ai_growth.recent_conversation_messages(self.db, 11, resumed)

        self.assertEqual(resumed, conversation_id)
        self.assertEqual([item["content"] for item in messages], ["上一问", "上一答"])


if __name__ == "__main__":
    unittest.main()
