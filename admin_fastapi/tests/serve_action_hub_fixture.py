"""Loopback-only action-page QA. Isolated SQLite and simulated identity."""
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api.h5_xiaoqing_actions import router, app_user, get_db
from app.services import h5_xiaoqing_actions as actions

path = Path(__file__).parent / ".action_hub_qa_20261019.db"
engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
with Session(engine) as db:
    db.execute(text("create table if not exists app_user(id integer primary key)"))
    if not db.execute(text("select id from app_user where id=1")).first():
        db.execute(text("insert into app_user(id) values(1)"))
    db.commit()
    actions.initialize_schema(db)


def db_session():
    with Session(engine) as db:
        yield db


app = FastAPI(title="Action hub local QA, simulated identity")
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5176"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.dependency_overrides[app_user] = lambda: {"id": 1}
app.dependency_overrides[get_db] = db_session

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8766)
