import json,unittest
from pathlib import Path
from sqlalchemy import create_engine,select,text
from sqlalchemy.orm import Session
from app.services.sleep_algorithm_score import score_result
from app.services.sleep_score_snapshots import meta,snapshots,save_snapshot,read_snapshot,target_minutes

FIXTURES=Path(__file__).parent/'fixtures/sleep_score_explanation'
class ExplanationContractTests(unittest.TestCase):
    def test_all_handoff_results_preserve_explanations_and_failure(self):
        for p in FIXTURES.glob('response-*.json'):
            with self.subTest(p=p.name):
                response=json.loads(p.read_text(encoding='utf-8'))
                score,info=score_result([{'ts':1,'sleepType':1}],lambda payload:response,True)
                self.assertEqual(info['scoreExplanation'],response['scoreExplanation'])
                self.assertEqual(info.get('durationDetails'),response.get('durationDetails'))
                if response['score'] is None:self.assertIsNone(score)
                else:self.assertEqual(score,response['score'])
    def test_optional_goal_is_real_input_not_a_default(self):
        seen=[]
        score_result([{'ts':1,'sleepType':1}],lambda payload:seen.append(payload) or {'score':80},True,target_sleep_minutes=480)
        self.assertEqual(seen[0]['targetSleepMinutes'],480)
        seen=[]
        score_result([{'ts':1,'sleepType':1}],lambda payload:seen.append(payload) or {'score':80},True)
        self.assertNotIn('targetSleepMinutes',seen[0])
    def test_snapshot_is_immutable_and_account_scoped(self):
        engine=create_engine('sqlite://');meta.create_all(engine)
        response=json.loads((FIXTURES/'response-normal.json').read_text(encoding='utf-8'))
        _,info=score_result([{'ts':1,'sleepType':1}],lambda payload:response,True)
        with Session(engine) as db:
            save_snapshot(db,1,'2026-11-21','signature',480,response['score'],info)
            frozen=read_snapshot(db,1,'2026-11-21','signature',540,True)
            self.assertEqual(frozen[1]['scoreExplanation']['items'][0]['evidence']['targetSleepMinutes'],480)
            self.assertIsNone(read_snapshot(db,1,'2026-11-21','signature',540,False))
            self.assertIsNone(read_snapshot(db,2,'2026-11-21','signature',480,True))
            self.assertEqual(db.execute(select(snapshots.c.id)).fetchall().__len__(),1)
        engine.dispose()
    def test_missing_or_placeholder_goal_not_invented(self):
        engine=create_engine('sqlite://')
        with Session(engine) as db:
            self.assertIsNone(target_minutes(db,1))
            db.execute(text('CREATE TABLE user_goal (user_id INTEGER, sleep_hour REAL)'))
            db.execute(text('INSERT INTO user_goal VALUES (1,8),(2,0)'));db.commit()
            self.assertEqual(target_minutes(db,1),480)
            self.assertIsNone(target_minutes(db,2))
        engine.dispose()

if __name__=='__main__':unittest.main()
