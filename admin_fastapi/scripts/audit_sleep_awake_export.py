"""Decode an exported raw queue payload without connecting to any database."""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path


def analyze(path):
    payload = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if isinstance(payload, str):
        payload = json.loads(payload)
    frames = payload['frames']
    points, problems = {}, []
    for index, frame in enumerate(frames):
        data = bytes.fromhex(frame['rawHex'])
        if len(data) < 8 or data[2] != 0x36:
            problems.append({'frame': index, 'reason': 'not-local-data'})
            continue
        offset = 8
        while offset + 21 <= len(data):
            rr_count = data[offset + 20]
            end = offset + 21 + rr_count * 2
            if end > len(data):
                problems.append({'frame': index, 'reason': 'truncated-record'})
                break
            seq = int.from_bytes(data[offset:offset + 4], 'little')
            stamp = int.from_bytes(data[offset + 4:offset + 8], 'little')
            time = datetime(1970, 1, 1) + timedelta(seconds=stamp, hours=8)
            row = {'seq': seq, 'time': time.isoformat(sep=' '), 'sleepType': data[offset + 17], 'frameIndex': index}
            if seq in points and points[seq] != row:
                problems.append({'seq': seq, 'reason': 'duplicate-sequence'})
            points[seq] = row
            offset = end
    rows = sorted(points.values(), key=lambda row: row['time'])
    groups = []
    for row in rows:
        if not groups or groups[-1]['sleepType'] != row['sleepType']:
            groups.append({'sleepType': row['sleepType'], 'start': row['time'], 'lastPoint': row['time'], 'points': 1})
        else:
            groups[-1]['lastPoint'] = row['time']
            groups[-1]['points'] += 1
    start, end = '2026-10-24 00:30:00', '2026-10-24 06:50:00'
    night = [row for row in rows if start <= row['time'] <= end]
    return {
        'frameCount': len(frames), 'pointCount': len(rows), 'problems': problems,
        'firstPoint': rows[0] if rows else None, 'lastPoint': rows[-1] if rows else None,
        'sleepTypeCounts': dict(Counter(row['sleepType'] for row in rows)),
        'withinReportedSleepWindow': {'start': start, 'end': end, 'counts': dict(Counter(row['sleepType'] for row in night))},
        'groups': groups, 'points': rows,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('input')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = analyze(args.input)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    result.pop('points')
    print(json.dumps(result, ensure_ascii=False, indent=2))
