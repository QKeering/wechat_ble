import json
import unittest
from types import SimpleNamespace
from app.services import family

class FamilyPermissionDefaultsTests(unittest.TestCase):
 def test_unknown_and_non_boolean_values_never_grant(self):
  for value in [None,'', '{}','broken','[]','null',[],True,{'sleep':'true'},{'sleep':1},{'sleep':[]},{'sleep':{}}, {'unknown':True}]:
   with self.subTest(value=value):
    self.assertFalse(any(family._parse_permissions(value).values()))
    self.assertFalse(family.has_permission({'status':'active','permissions':value},'sleep'))
    self.assertFalse(any(json.loads(family._permissions_payload(value)).values()))
 def test_explicit_grants_remain_and_no_input_is_mutated(self):
  raw={'sleep':True,'deviceStatus':False};before=dict(raw)
  for value in [raw,json.dumps(raw)]:
   result=family._parse_permissions(value)
   self.assertTrue(result['sleep']);self.assertFalse(result['vitalSigns']);self.assertFalse(result['deviceStatus'])
   self.assertTrue(family.has_permission({'status':'active','permissions':value},'sleep'))
   self.assertFalse(family.has_permission({'status':'paused','permissions':value},'sleep'))
  self.assertEqual(raw,before)
  all_granted={key:True for key in family.DEFAULT_PERMISSIONS}
  self.assertEqual(family._parse_permissions(json.dumps(all_granted)),all_granted)
 def test_missing_status_cannot_enable_saved_scope(self):
  for status in [None,'',0,1,True,'pending','paused','cancelled','unknown']:
   self.assertFalse(family.has_permission({'status':status,'permissions':{'sleep':True}},'sleep'))
  with self.assertRaises(ValueError):family.require_permission({'permissions':{'sleep':True}},'sleep')
 def test_pending_relation_is_not_promoted_when_member_is_created(self):
  for status,expected in [(0,'pending'),(1,'active'),(2,'paused'),(None,'unknown'),(True,'unknown'),(99,'unknown')]:
   writes=[]
   row={'guardian_user_id':4,'elder_user_id':6,'status':status,'permission_scope':json.dumps({'sleep':True})}
   def execute(statement,params):
    sql=str(statement)
    if 'select r.*' in sql:return SimpleNamespace(first=lambda:SimpleNamespace(_mapping=row))
    if 'select id from family_member' in sql:return SimpleNamespace(scalar=lambda:None)
    writes.append(params);return SimpleNamespace(lastrowid=7)
   self.assertEqual(family._ensure_member_for_relation(SimpleNamespace(execute=execute),3),7)
   self.assertEqual(writes[0]['status'],expected)
   parsed=json.loads(writes[0]['permissions']);self.assertTrue(parsed['sleep']);self.assertFalse(parsed['vitalSigns'])
 def test_unknown_scope_masks_public_device_and_health_payload(self):
  member={'status':'active','permissions':None,'deviceMac':'private','battery':0}
  self.assertNotIn('deviceMac',family.public_member(member));self.assertNotIn('battery',family.public_member(member))
  self.assertEqual(family.filter_summary_by_permissions({'heartRateAvg':80,'sleepScore':75,'totalSteps':0},member),{})
  self.assertEqual(family.filter_health_payload_by_permissions({'sleep':{'score':75},'activity':{'steps':0}},member),{})

class FamilyRelationUpdateTests(unittest.TestCase):
 def run_update(self,payload):
  writes=[];commits=[]
  row={'id':3,'guardian_user_id':4,'elder_user_id':6,'claim_status':1,'status':1,'permission_scope':'{}'}
  def execute(statement,params):
   sql=str(statement)
   if sql.lstrip().startswith('select'):return SimpleNamespace(first=lambda:SimpleNamespace(_mapping=row))
   writes.append((sql,params));return SimpleNamespace()
  db=SimpleNamespace(execute=execute,commit=lambda:commits.append(True))
  return db,writes,commits
 def test_explicit_empty_scope_clears_both_relation_and_member(self):
  db,writes,commits=self.run_update({})
  family.update_relation(db,6,3,{'permissionScope':{},'permissions':{'sleep':True}})
  relation=next(params for sql,params in writes if 'update family_relation' in sql)
  member=next(params for sql,params in writes if 'update family_member set permissions' in sql)
  self.assertFalse(any(json.loads(relation['permission_scope']).values()))
  self.assertEqual(json.loads(relation['permission_scope']),json.loads(member['permissions']))
  self.assertEqual(commits,[True])
 def test_omitted_scope_does_not_clear_existing_permission(self):
  db,writes,commits=self.run_update({})
  family.update_relation(db,6,3,{'displayName':'new name'})
  relation=next(params for sql,params in writes if 'update family_relation' in sql)
  self.assertIsNone(relation['permission_scope'])
  self.assertFalse(any('update family_member set permissions' in sql for sql,_ in writes))
 def test_unknown_status_never_writes_active_or_commits(self):
  for status in ['unknown','ACTIVE','1','',False,0,True,1,{'status':'active'}]:
   db,writes,commits=self.run_update({})
   with self.subTest(status=status),self.assertRaises(ValueError):
    family.update_relation(db,6,3,{'status':status})
   self.assertEqual(writes,[]);self.assertEqual(commits,[])
 def test_known_statuses_remain_explicit(self):
  for name,value in family.RELATION_STATUS.items():self.assertEqual(family._status_to_relation_status(name),value)

if __name__=='__main__':unittest.main()
