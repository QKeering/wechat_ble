"""Read-only orphan inventory; never deletes published or draft references."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from app.db.session import SessionLocal
from app.services.activity_media import media
from app.services.tiansui_activities import activities
if __name__=='__main__':
 with SessionLocal() as db:
  referenced=set()
  for value in db.execute(select(activities.c.content)).scalars():
   content=json.loads(value)
   if content.get('cover'):referenced.add(content['cover'])
   for block in content.get('content_blocks',[]):
    if block.get('type')=='image':referenced.add(block.get('path'))
  print(json.dumps([{'id':r['id'],'path':r['path'],'created':r['created'],'referenced':r['path'] in referenced} for r in db.execute(select(media)).mappings()],indent=2))
