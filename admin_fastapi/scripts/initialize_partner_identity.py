"""Trusted local schema initialization only. Does not grant consent or set credentials."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.services.partner_identity import initialize_schema

if __name__ == '__main__':
    with SessionLocal() as db:
        initialize_schema(db)
    print('Partner identity schema initialized; no credentials, proofs or user grants created.')
