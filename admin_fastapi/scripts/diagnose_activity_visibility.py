"""Read-only activity diagnostics, no credentials or customer profile output."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import inspect,select,text
from app.db.session import SessionLocal
from app.services import tiansui_activities as service,partner_identity as identity

def diagnose(db,owner):
    required=['app_user','partner_identity_link','tiansui_activity','tiansui_activity_target','tiansui_activity_read']
    inspector=inspect(db.get_bind())
    missing=[name for name in required if not inspector.has_table(name)]
    if missing:return {'status':'schema_missing','tables':missing}
    user=db.execute(text('select status,del_flag from app_user where id=:owner'),{'owner':owner}).mappings().first()
    linked=db.execute(select(identity.links.c.owner).where(identity.links.c.partner==identity.PARTNER,identity.links.c.owner==owner)).first()
    rows=db.execute(select(service.activities).join(service.targets,service.targets.c.activity==service.activities.c.id).where(service.targets.c.owner==owner)).mappings().all()
    seen=set(db.execute(select(service.reads.c.activity,service.reads.c.notice).where(service.reads.c.owner==owner)).all())
    items=[]
    for row in rows:
        data=json.loads(row['content']);ended=None
        try:ended=service.clock(data['end_time'])<=service.now()
        except (KeyError,ValueError,TypeError):pass
        items.append({'activity_id':row['id'],'version':row['version'],'state':row['state'],
            'notice':row['notice'],'ended':ended,'read':(row['id'],row['notice']) in seen})
    return {'status':'ok','account_active':bool(user and user['status']==0 and user['del_flag']==0),
        'current_tiansui_link':bool(linked),'targeted_activity_count':len(items),'activities':items,
        'all_activity_count':db.execute(text('select count(*) from tiansui_activity')).scalar()}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--user-id',type=int,required=True);args=parser.parse_args()
    with SessionLocal() as db:
        try:print(json.dumps(diagnose(db,args.user_id),ensure_ascii=True,indent=2))
        except Exception as exc:
            print(json.dumps({'status':'diagnostic_failed','error_type':type(exc).__name__}));sys.exit(1)
