import unittest
from pathlib import Path
from fastapi import FastAPI,APIRouter
from starlette.routing import Match
class ActivityRouting(unittest.TestCase):
 def test_concrete_activity_routes_precede_app_fallback(self):
  # Load the actual main registration order, without connecting production resources.
  from app.api.tiansui_activities import router as activity
  source=(Path(__file__).resolve().parents[1]/'app/main.py').read_text(encoding='utf-8')
  self.assertLess(source.index('app.include_router(tiansui_activities_router)'),source.index('app.include_router(app_router)'))
  app=FastAPI();app.include_router(activity)
  fallback=APIRouter()
  @fallback.get('/app/{path:path}')
  def catchall(path:str):return {'code':501}
  app.include_router(fallback)
  for path,method,name in [('/app/tiansui-activities','GET','listing'),('/app/tiansui-activities/synthetic','GET','detail'),('/app/tiansui-activities/synthetic/read','POST','mark')]:
   matches=[r for r in app.routes if r.matches({'type':'http','path':path,'method':method})[0]==Match.FULL]
   self.assertEqual(matches[0].endpoint.__name__,name)
