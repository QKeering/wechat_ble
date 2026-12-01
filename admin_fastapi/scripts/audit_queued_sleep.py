"""Read-only queued raw payload inspection using current legacy decoder; no job execution."""
import argparse,json,sys
from collections import Counter
from datetime import datetime,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.db.session import engine
from scripts.audit_sleep_awake import decode_frame
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--job-id',type=int,required=True);a=p.parse_args()
 with engine.connect() as db:
  row=db.execute(text('select id,status,device_mac_norm,payload_json from ring_history_raw_upload_job where id=:id'),{'id':a.job_id}).mappings().first()
  if not row:raise SystemExit('job_not_found')
  payload=json.loads(row['payload_json']);frames=payload.get('frames',[])
  points={};errors=0;commands=Counter();unparsed=0
  for frame in frames:
   try:
    raw=frame.get('rawHex') or frame.get('raw_hex') or frame.get('raw') or ''
    data=bytes.fromhex(raw.replace(' ',''))
    commands[data[2] if len(data)>2 else -1]+=1
    decoded=decode_frame(raw)
    if not decoded:unparsed+=1
    for stamp,state in decoded:
     moment=datetime(1970,1,1)+timedelta(seconds=stamp,hours=8)
     if datetime(2026,11,10,21)<=moment<datetime(2026,11,11,11):points[moment]=state
   except (ValueError,TypeError,OverflowError,AttributeError):errors+=1
  print(json.dumps({'job_id':row['id'],'status':row['status'],'frames':len(frames),'command_counts':dict(commands),'unparsed_frames':unparsed,'errors':errors,'night_points':len(points),'sleep_byte_counts':dict(Counter(points.values())),'first':str(min(points)) if points else None,'last':str(max(points)) if points else None,'decoder':'current_legacy_layout_offset17_not_independently_confirmed_for_L29'},ensure_ascii=True))
