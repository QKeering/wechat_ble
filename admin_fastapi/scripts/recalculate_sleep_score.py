"""Operator-run, one customer/date only. Upstream failure preserves existing score."""
import argparse,json,sys
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.db.session import SessionLocal
from app.services.sleep_algorithm_score import resolve_score

def recalculate(db,user_id,day,apply=False,resolver=resolve_score):
    rows=db.execute(text('select id,sleep_score from health_daily_summary where user_id=:owner and record_date=:day'),{'owner':user_id,'day':day}).mappings().all()
    if len(rows)!=1:
        score,info=resolver(db,user_id,day)
        return {'date':day,'status':'summary_missing_or_ambiguous','matched_rows':len(rows),
                'new_score':score,'algorithm':info,'applied':False}
    score,info=resolver(db,user_id,day)
    result={'date':day,'previous_score':rows[0]['sleep_score'],'new_score':score,'algorithm':info,'applied':False}
    if info.get('status')!='success' or score is None:
        result['status']='not_updated';return result
    if apply:
        changed=db.execute(text("""update health_daily_summary set sleep_score=:score,update_time=CURRENT_TIMESTAMP
            where id=:id and user_id=:owner and record_date=:day
            and (sleep_score=:old or (sleep_score is null and :old is null))"""),
            {'score':score,'id':rows[0]['id'],'owner':user_id,'day':day,'old':rows[0]['sleep_score']})
        if changed.rowcount!=1:db.rollback();return {**result,'status':'concurrent_update_retry'}
        db.commit();result['applied']=True
    result['status']='success';return result

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--user-id',type=int,required=True);parser.add_argument('--date',type=date.fromisoformat,required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    with SessionLocal() as db:
        result=recalculate(db,args.user_id,args.date.isoformat(),args.apply)
        print(json.dumps(result,ensure_ascii=True,default=str))
        if result.get('status')!='success':sys.exit(1)
