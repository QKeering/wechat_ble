import io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.services import activity_media as service
class MediaTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');self.db=Session(self.engine);self.tmp=tempfile.TemporaryDirectory();self.patch=patch.object(service,'ROOT',Path(self.tmp.name));self.patch.start()
 def tearDown(self):self.db.close();self.engine.dispose();self.patch.stop();self.tmp.cleanup()
 def image(self):
  out=io.BytesIO();image=Image.new('RGB',(120,80),'white');exif=Image.Exif();exif[270]='synthetic metadata';image.save(out,format='JPEG',exif=exif);return out.getvalue()
 def test_upload_strip_exif_idempotent_and_reference(self):
  data=self.image();result=service.upload(self.db,data,'image/jpeg','synthetic-image-001')
  self.assertEqual(result,service.upload(self.db,data,'image/jpeg','synthetic-image-001'))
  with Image.open(Path(self.tmp.name)/(result['id']+'.jpg')) as image:self.assertFalse(image.getexif())
  service.validate_paths(self.db,{'cover':result['path']})
  self.db.execute(service.media.update().values(partner='other-partner'));self.db.commit()
  with self.assertRaises(HTTPException):service.validate_paths(self.db,{'cover':result['path']})
  with self.assertRaises(HTTPException):service.validate_paths(self.db,{'cover':'/profile/activities/unowned.jpg'})
 def test_fake_size_and_conflict(self):
  with self.assertRaises(HTTPException):service.upload(self.db,b'not image','image/jpeg','synthetic-image-001')
  with patch.object(service,'MAX_BYTES',2):
   with self.assertRaises(HTTPException):service.upload(self.db,self.image(),'image/jpeg','synthetic-image-001')
  service.upload(self.db,self.image(),'image/jpeg','synthetic-image-001')
  with self.assertRaises(HTTPException):service.upload(self.db,b'different','image/jpeg','synthetic-image-001')
 def test_blocks_reject_html_shape_and_unknown_fields(self):
  from app.api.tiansui_activities import Content
  values={'title':'Synthetic','start_time':'2026-11-10T09:00:00+08:00','end_time':'2026-11-11T09:00:00+08:00'}
  result=Content(**values,content_blocks=[{'type':'text','text':'<script>literal text</script>'}]);self.assertEqual(result.content_blocks[0].type,'text')
  with self.assertRaises(Exception):Content(**values,content_blocks=[{'type':'html','html':'anything'}])
