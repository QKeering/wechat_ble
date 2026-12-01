"""Preview by default. Restore only proven lost L19 activity bytes, one account/day/device."""
import argparse,json,sys
from pathlib import Path
from datetime import date,datetime,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.services.activity_signal import native_activity_points

def plan_repair(db,owner,day,mac):
    norm=mac.replace(':','').replace('-','').lower()
    if len(norm)!=12 or any(c not in '0123456789abcdef' for c in norm):raise ValueError('Invalid MAC')
    start=datetime.combine(date.fromisoformat(str(day)),datetime.min.time());end=start+timedelta(days=1)
    rows=db.execute(text('''SELECT id,record_time,motion_intensity FROM health_raw
       WHERE user_id=:owner AND lower(replace(replace(device_mac,':',''),'-',''))=:mac
       AND record_time>=:start AND record_time<:end'''),{'owner':owner,'mac':norm,'start':start,'end':end}).mappings()
    keyed={}
    for row in rows:
        stamp=datetime.fromisoformat(str(row['record_time']));keyed.setdefault(stamp,[]).append(row)
    plan=[]
    for point in native_activity_points(db,owner,day):
        if point['deviceMac']!=norm or point['value']<=4:continue
        candidates=keyed.get(point['recordTime'],[])
        if len(candidates)!=1 or candidates[0]['motion_intensity']!=0:continue
        row=candidates[0];plan.append({'id':row['id'],'record_time':str(row['record_time']),'old':0,'new':point['value']})
    return plan

def apply_repair(db,owner,mac,plan):
    norm=mac.replace(':','').replace('-','').lower()
    for row in plan:
        result=db.execute(text('''UPDATE health_raw SET motion_intensity=:new
          WHERE id=:id AND user_id=:owner AND record_time=:stamp AND motion_intensity=:old
          AND lower(replace(replace(device_mac,':',''),'-',''))=:mac'''),
          {**row,'owner':owner,'stamp':row['record_time'],'mac':norm})
        if result.rowcount!=1:db.rollback();raise RuntimeError('Concurrent change; transaction rolled back')
    db.commit()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user-id',type=int,required=True);parser.add_argument('--date',type=date.fromisoformat,required=True)
    parser.add_argument('--device-mac',required=True);parser.add_argument('--apply',action='store_true')
    parser.add_argument('--output',required=True,help='Save before/after evidence before writing')
    args=parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        plan=plan_repair(db,args.user_id,args.date,args.device_mac)
        output=Path(args.output)
        if output.exists():raise SystemExit('Choose a new output path; preserve earlier repair evidence')
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps({'user_id':args.user_id,'date':str(args.date),'mac':args.device_mac,'plan':plan},indent=2),encoding='utf-8')
        if args.apply:apply_repair(db,args.user_id,args.device_mac,plan)
        else:db.rollback()
        print(json.dumps({'candidates':len(plan),'applied':args.apply,'evidence':str(output.resolve())}))
