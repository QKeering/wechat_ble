"""Export MySQL schema metadata only; never reads business rows or changes schema."""
import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.db.session import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', default='exports/data-dictionary')
    args = parser.parse_args()
    if engine.dialect.name not in ('mysql', 'mariadb'):
        raise RuntimeError('请在已配置生产数据库连接的服务器项目环境中运行；不导出本地默认数据库。')
    with engine.connect() as conn:
        schema = conn.execute(text('SELECT DATABASE()')).scalar_one()
        tables = [dict(r) for r in conn.execute(text('''
            SELECT TABLE_NAME, TABLE_TYPE, TABLE_COMMENT
            FROM information_schema.TABLES WHERE TABLE_SCHEMA=:schema
            ORDER BY TABLE_NAME
        '''), {'schema': schema}).mappings()]
        columns = [dict(r) for r in conn.execute(text('''
            SELECT TABLE_NAME, ORDINAL_POSITION, COLUMN_NAME, COLUMN_TYPE,
                   IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, EXTRA, COLUMN_COMMENT
            FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=:schema
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        '''), {'schema': schema}).mappings()]
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    dest = Path(args.output_dir) / stamp
    dest.mkdir(parents=True, exist_ok=False)
    purposes = {t['TABLE_NAME']: t['TABLE_COMMENT'] or '待核实（数据库未注释）' for t in tables}
    with (dest / '表目录.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['表名', '用途（数据库注释）', '对象类型', '字段数'])
        for t in tables:
            writer.writerow([t['TABLE_NAME'], purposes[t['TABLE_NAME']], t['TABLE_TYPE'],
                             sum(c['TABLE_NAME'] == t['TABLE_NAME'] for c in columns)])
    with (dest / '字段字典.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['表名', '表用途', '字段序号', '字段名', '字段类型', '字段含义（数据库注释）',
                         '可为空', '默认值', '索引标识', '附加属性'])
        for c in columns:
            writer.writerow([c['TABLE_NAME'], purposes[c['TABLE_NAME']], c['ORDINAL_POSITION'],
                             c['COLUMN_NAME'], c['COLUMN_TYPE'], c['COLUMN_COMMENT'] or '待核实（数据库未注释）',
                             c['IS_NULLABLE'], c['COLUMN_DEFAULT'], c['COLUMN_KEY'], c['EXTRA']])
    (dest / 'schema.json').write_text(json.dumps({'schema': schema, 'exported_at': stamp,
        'tables': tables, 'columns': columns}, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'output': str(dest.resolve()), 'tables': len(tables), 'columns': len(columns),
        'missing_table_comments': sum(not t['TABLE_COMMENT'] for t in tables),
        'missing_column_comments': sum(not c['COLUMN_COMMENT'] for c in columns)}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('导出失败：' + type(exc).__name__ + '；请检查数据库连接及元数据读取权限。', file=sys.stderr)
        sys.exit(1)
