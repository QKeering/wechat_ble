import unittest
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api import xiaoqing_v3 as v


class TopicReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        v.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.topic = v.create_topic(v.TopicBody(title='Synthetic review'), '4', self.db)['data']['id']

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def test_review_separate_from_concern_and_no_ai_or_sharing(self):
        concern = v.reflection_put(self.topic, v.ReflectionBody(version=0, duration='one week', note='concern'), '4', self.db)['data']
        review = v.topic_review_put(self.topic, v.TopicReviewBody(version=0, note='a separate review'), '4', self.db)['data']
        self.assertEqual(v.reflection_get(self.topic, '4', self.db)['data'], concern)
        self.assertEqual(v.topic_review_get(self.topic, '4', self.db)['data']['review']['note'], 'a separate review')
        self.assertFalse(review['aiUse']); self.assertFalse(review['externalSharing'])

    def test_replay_and_concurrent_edit(self):
        body = v.TopicReviewBody(version=0, note='review')
        saved = v.topic_review_put(self.topic, body, '4', self.db)['data']
        self.assertEqual(v.topic_review_put(self.topic, body, '4', self.db)['data'], saved)
        with self.assertRaises(HTTPException) as error:
            v.topic_review_put(self.topic, v.TopicReviewBody(version=0, note='changed'), '4', self.db)
        self.assertEqual(error.exception.status_code, 409)

    def test_other_owner_and_empty_note_rejected(self):
        for owner in ['6']:
            with self.assertRaises(HTTPException): v.topic_review_get(self.topic, owner, self.db)
            with self.assertRaises(HTTPException): v.topic_review_put(self.topic, v.TopicReviewBody(version=0, note='text'), owner, self.db)
        with self.assertRaises(HTTPException) as error:
            v.topic_review_put(self.topic, v.TopicReviewBody(version=0, note='  '), '4', self.db)
        self.assertEqual(error.exception.status_code, 422)

    def test_status_is_not_an_outcome_and_does_not_request_new_health(self):
        with patch.object(v, 'daily_summary') as health, patch.object(v.ai_v3, 'chat') as chat:
            status = v.topic_review_get(self.topic, '4', self.db)['data']['status']
        health.assert_not_called(); chat.assert_not_called()
        self.assertEqual(status['scope'], 'not_current')
        self.assertIsNone(status['service'])
        self.assertEqual(status['outcome'], 'not_assessed')

    def test_service_submission_does_not_become_acceptance(self):
        v.put(self.db, '4', 'synthetic-service', 'service_request', 0,
              {'topicId': self.topic, 'state': 'submitted', 'submittedAt': v.stamp(), 'acceptance': None, 'appointment': None, 'completion': None})
        status = v.topic_review_get(self.topic, '4', self.db)['data']['status']
        self.assertTrue(status['service']['submitted'])
        self.assertFalse(status['service']['acceptance'])
        self.assertFalse(status['service']['completion'])
        self.assertEqual(status['outcome'], 'not_assessed')

    def test_expired_scope_does_not_supply_review_data(self):
        v.put(self.db, '4', 's-' + self.topic, 'scope', 0,
              {'topicId': self.topic, 'expiresAt': '2020-01-01T00:00:00+00:00', 'revoked': False,
               'records': [{'type': 'sleep'}, {'type': 'report'}]})
        with patch.object(v, 'daily_summary') as health:
            status = v.topic_review_get(self.topic, '4', self.db)['data']['status']
        health.assert_not_called()
        self.assertEqual(status['scope'], 'not_current')
        self.assertEqual(status['deviceRecordCount'], 0)
        self.assertEqual(status['reportSourceCount'], 0)
