"""Operator-run schema-only diagnostics: no customer rows, credentials or writes."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import inspect
from app.db.session import engine
from app.services.partner_health_sync import DATASETS


def inspect_schema(bind):
    inspector = inspect(bind)
    result = {'dialect': bind.dialect.name, 'datasets': {}}
    for name, spec in DATASETS.items():
        if not inspector.has_table(spec['table']):
            result['datasets'][name] = {'status': 'source_table_unavailable'}
            continue
        columns = {c['name']: str(c['type']) for c in inspector.get_columns(spec['table'])}
        clocks = [c for c in ('update_time','last_seen_at','create_time','received_at','created_at','first_seen_at') if c in columns]
        result['datasets'][name] = {'table': spec['table'], 'columns': columns,
            'missing_required': sorted({spec['id'],spec['time'],'user_id'}-columns.keys()),
            'sync_columns': clocks, 'record_time_only': not clocks}
    return result


if __name__ == '__main__':
    try:
        print(json.dumps(inspect_schema(engine), ensure_ascii=False, indent=2))
    except Exception as exc:
        original = getattr(exc, 'orig', None)
        args = getattr(original, 'args', ())
        print(json.dumps({'status':'diagnostic_failed','error_type':type(exc).__name__,
            'db_errno':args[0] if args and type(args[0]) is int else None}))
        sys.exit(1)
