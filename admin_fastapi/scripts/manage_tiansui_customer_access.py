"""Trusted operator-only cooperation configuration; never a public or CRM-called API."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from app.db.session import SessionLocal
from app.services import partner_identity as identity
from app.services.partner_customer_access import customers, provision, utc


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--config-file',help='private operator JSON file; no credentials in file')
    group.add_argument('--revoke-external-id',help='revoke cooperation access immediately; preserve stable mapping')
    parser.add_argument('--reason-reference',help='actual documented access-change reference; no personal information')
    args=parser.parse_args()
    with SessionLocal() as db:
        identity.initialize_schema(db)
        if args.revoke_external_id:
            if not args.reason_reference or len(args.reason_reference)>128:
                parser.error('documented --reason-reference required')
            found=db.execute(select(customers).where(customers.c.partner==identity.PARTNER,customers.c.external_id==args.revoke_external_id)).mappings().first()
            if not found:
                parser.error('cooperation customer not found')
            db.execute(customers.update().where(customers.c.partner==identity.PARTNER,customers.c.owner==found['owner']).values(revoked_at=datetime.utcnow(),revision=uuid4().hex))
            db.execute(identity.audits.insert().values(id=uuid4().hex,request_id='admin_'+uuid4().hex,partner=identity.PARTNER,result='customer_access_revoked',http_status=200,created_at=datetime.utcnow()))
            db.commit()
            print('Cooperation access revoked; no business or cached CRM records deleted.')
            return
        payload=json.loads(Path(args.config_file).read_text(encoding='utf-8'))
        allowed={'owner','scopes','purpose','basis_type','basis_ref','effective_at','expires_at','fields','device_periods'}
        if not isinstance(payload,dict) or set(payload)-allowed:
            parser.error('unknown configuration fields')
        payload['effective_at']=utc(payload['effective_at'])
        payload['expires_at']=utc(payload['expires_at'])
        provision(db,**payload)
        print('Cooperation configuration saved; no client consent generated and no health data exported.')


if __name__=='__main__':
    main()
