import unittest
from unittest.mock import patch
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api import qkeer_activities as api
from app.services import activity_lottery as service

class ActivityVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://');service.metadata.create_all(self.engine);self.db=Session(self.engine)
        for key,state,audience in [('public','published','all'),('private','published','targeted'),('draft','draft','all'),('hidden','withdrawn','all')]:
            self.db.execute(service.campaigns.insert().values(id=key,title=key,state=state,audience=audience,rules='规则'))
        self.db.execute(service.targets.insert().values(activity_id='private',user_id=1));self.db.commit()
    def tearDown(self):self.db.close();self.engine.dispose()
    def test_list_only_authorized_and_published(self):
        with patch.object(api.partner,'visible',return_value=[]):
            first=api.listing(0,20,{'id':1},self.db)['data']['items']
            second=api.listing(0,20,{'id':2},self.db)['data']['items']
        self.assertEqual({r['id'] for r in first},{'public','private'})
        self.assertEqual({r['id'] for r in second},{'public'})
    def test_qr_does_not_bypass_target_permission(self):
        with self.assertRaises(HTTPException):api.detail('private',{'id':2},self.db)
        with self.assertRaises(HTTPException):api.detail('draft',{'id':1},self.db)
    def test_order_not_disclosed_to_another_owner(self):
        self.db.execute(service.orders.insert().values(id='o1',activity_id='public',user_id=1,prize_id='p1',prize_name='券',amount_yuan=1500,code='A'*32,state='pending',created_at='2026-11-19T00:00:00+08:00'));self.db.commit()
        self.assertEqual(api.detail('public',{'id':1},self.db)['data']['order']['id'],'o1')
        self.assertIsNone(api.detail('public',{'id':2},self.db)['data']['order'])
    def test_unknown_state_not_applied(self):
        with patch.object(api,'actor',return_value='staff'):
            with self.assertRaises(HTTPException):api.state('public',api.State(state='reset'),None,self.db)

    def test_routes_precede_generic_admin_and_app_handlers(self):
        # Reproduce actual registration order without running main's unrelated
        # production schema initializers against the local test database.
        import ast
        from pathlib import Path
        from fastapi import FastAPI
        from app.api.admin import router as admin_router
        from app.api.app import router as app_router
        app=FastAPI()
        routers={'qkeer_activities_router':api.router,'admin_router':admin_router,'app_router':app_router}
        tree=ast.parse((Path(__file__).resolve().parents[1]/'app/main.py').read_text(encoding='utf-8-sig'))
        factory=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='create_app')
        for statement in factory.body:
            if isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Call) and isinstance(statement.value.func,ast.Attribute) and statement.value.func.attr=='include_router':
                arg=statement.value.args[0]
                if isinstance(arg,ast.Name) and arg.id in routers:app.include_router(routers[arg.id])
        from starlette.routing import Match
        for method,path,expected in [('GET','/app/activities',api.listing),('POST','/app/activity-lottery/demo/draw',api.draw),('POST','/admin/qkeer-activities/redeem',api.redeem),('GET','/admin/qkeer-activities/demo/orders',api.admin_orders)]:
            scope={'type':'http','path':path,'method':method,'root_path':''}
            matched=next(route for route in app.routes if route.matches(scope)[0]==Match.FULL)
            self.assertIs(matched.endpoint,expected)

if __name__=='__main__':unittest.main()
