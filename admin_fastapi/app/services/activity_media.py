"""Public marketing images only. Never use this storage for private reports."""
import io,hashlib,re
from pathlib import Path
from datetime import datetime,timezone
from uuid import uuid4
from sqlalchemy import Table,Column,String,Integer,select
from fastapi import HTTPException
from app.services.tiansui_activities import metadata
media=Table('tiansui_activity_media',metadata,Column('id',String(32),primary_key=True),Column('partner',String(32),nullable=False),Column('request_id',String(64),nullable=False,unique=True),Column('digest',String(64),nullable=False),Column('path',String(160),nullable=False,unique=True),Column('width',Integer),Column('height',Integer),Column('size',Integer),Column('created',String(40)))
ROOT=Path('uploads/activity_media')
MAX_BYTES=5*1024*1024

def upload(db,data,mime,request_id):
 from PIL import Image,ImageOps
 if not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',request_id):raise HTTPException(422,'invalid request id')
 if len(data)>MAX_BYTES or not data:raise HTTPException(413,'file size limit')
 digest=hashlib.sha256(data).hexdigest()
 metadata.create_all(db.get_bind(),checkfirst=True)
 old=db.execute(select(media).where(media.c.request_id==request_id)).mappings().first()
 if old:
  if old['digest']!=digest:raise HTTPException(409,'upload request conflict')
  return present(old)
 try:
  with Image.open(io.BytesIO(data)) as image:
   expected={'image/jpeg':'JPEG','image/png':'PNG','image/webp':'WEBP'}.get(mime)
   if not expected or image.format!=expected or getattr(image,'n_frames',1)!=1 or image.width*image.height>20000000:raise ValueError()
   image.verify()
  with Image.open(io.BytesIO(data)) as image:
   clean=ImageOps.exif_transpose(image).convert('RGB');clean.thumbnail((2560,2560))
   output=io.BytesIO();clean.save(output,format='JPEG',quality=88)
   width,height=clean.size;clean.close()
 except Exception:raise HTTPException(422,'invalid image or pixel limit')
 identifier=uuid4().hex;ROOT.mkdir(parents=True,exist_ok=True)
 target=ROOT/(identifier+'.jpg');target.write_bytes(output.getvalue())
 row={'id':identifier,'partner':'tiansui','request_id':request_id,'digest':digest,'path':'/profile/activities/'+identifier+'.jpg','width':width,'height':height,'size':len(output.getvalue()),'created':datetime.now(timezone.utc).isoformat()}
 try:
  db.execute(media.insert().values(**row));db.commit()
 except Exception:
  db.rollback();target.unlink(missing_ok=True);raise
 return present(row)
def present(row):return {k:row[k] for k in ('id','path','width','height','size')}
def validate_paths(db,content):
 paths=[content.get('cover')]+[b.get('path') for b in content.get('content_blocks',[]) if b['type']=='image']
 for path in filter(None,paths):
  if not db.execute(select(media.c.id).where(media.c.path==path,media.c.partner=='tiansui')).first():raise HTTPException(422,'image must be uploaded by this partner')
