import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.services.tiansui_activities import init
if __name__=='__main__':
    with SessionLocal() as db: init(db)
    print('Activity schema initialized; no activities or targets created.')
