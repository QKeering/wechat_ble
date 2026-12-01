"""Read-only, sanitized raw-frame audit. Run in the deployed backend directory."""
import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.db.session import engine


def decode_frame(raw_hex):
    data = bytes.fromhex(str(raw_hex or '').replace(' ', ''))
    if len(data) < 8 or data[2] != 0x36:
        return []
    records, offset = [], 8
    while offset + 21 <= len(data):
        rr_count = data[offset + 20]
        end = offset + 21 + rr_count * 2
        if end > len(data):
            break
        records.append((int.from_bytes(data[offset + 4:offset + 8], 'little'), data[offset + 17]))
        offset = end
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--user-id', type=int, required=True)
    parser.add_argument('--device-mac', required=True)
    parser.add_argument('--end-date', type=date.fromisoformat, required=True)
    parser.add_argument('--days', type=int, default=7)
    args = parser.parse_args()
    if not 1 <= args.days <= 14:
        parser.error('--days must be between 1 and 14')
    mac = args.device_mac.replace(':', '').replace('-', '').lower()
    with engine.connect() as conn:
        # No schema initialization, updates, repair jobs, or commits.
        conn.exec_driver_sql('SET TRANSACTION READ ONLY')
        try:
            for index in reversed(range(args.days)):
                night = args.end_date - timedelta(days=index)
                start = datetime.combine(night - timedelta(days=1), datetime.min.time()) + timedelta(hours=21)
                end = datetime.combine(night, datetime.min.time()) + timedelta(hours=11)
                params = {'uid': args.user_id, 'mac': mac, 'start': start, 'end': end}
                frames = conn.execute(text('''
                    SELECT raw_hex FROM ring_history_raw_frame
                    WHERE user_id=:uid AND lower(replace(replace(device_mac, ':', ''), '-', ''))=:mac
                    AND record_time_start <= :end AND coalesce(record_time_end,record_time_start) >= :start
                '''), params).scalars().all()
                points, malformed = {}, 0
                for frame in frames:
                    try:
                        for stamp, state in decode_frame(frame):
                            # Device timestamps are Unix seconds; show China-local calendar windows.
                            moment = datetime(1970, 1, 1) + timedelta(seconds=stamp, hours=8)
                            if start <= moment < end:
                                points[moment] = state
                    except (ValueError, OverflowError):
                        malformed += 1
                histogram = Counter(points.values())
                awake_times = [t.strftime('%H:%M') for t, state in sorted(points.items()) if state == 1]
                stored = conn.execute(text('''
                    SELECT sleep_state, count(*) AS count FROM health_raw
                    WHERE user_id=:uid AND lower(replace(replace(device_mac, ':', ''), '-', ''))=:mac
                    AND record_time >= :start AND record_time < :end
                    GROUP BY sleep_state
                '''), params).mappings().all()
                print(json.dumps({
                    'date': night.isoformat(), 'window': 'previous-day 21:00 to 11:00 China time',
                    'frameCount': len(frames), 'malformedFrameCount': malformed,
                    'rawPointCount': len(points), 'rawSleepTypeCounts': dict(histogram),
                    'rawAwakeTimeSample': awake_times[:24],
                    'storedSleepStateCounts': {str(row['sleep_state']): row['count'] for row in stored},
                    'note': 'Raw type 1 is awake. Window includes pre/post-sleep waking; not final nocturnal awakening count.'
                }, ensure_ascii=False))
        finally:
            conn.rollback()


if __name__ == '__main__':
    main()
