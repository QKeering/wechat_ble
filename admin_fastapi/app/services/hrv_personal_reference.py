"""HRV personal reference V1. Never promotes legacy unqualified values to evidence."""
from datetime import date, timedelta
from math import isfinite
from statistics import median

VERSION = 'hrv-personal-reference-v1'
IDENTITY = ('deviceInstance', 'deviceModel', 'metric', 'algorithmVersion', 'source', 'aggregation')


def from_windows(metadata, windows):
    """Trusted ingestion adapter: distinct nonoverlapping, qualified five-minute windows."""
    accepted = []
    seen = set()
    for window in windows:
        if not isinstance(window, dict):
            continue
        start = window.get('startEpochSeconds')
        value = number(window.get('valueMs'))
        ratio, corrected = number(window.get('validIntervalRatio')), number(window.get('correctedIntervalRatio'))
        if (number(start) is None or start in seen or value is None or value <= 0
                or window.get('durationSeconds') != 300 or ratio is None or not .9 <= ratio <= 1
                or corrected is None or not 0 <= corrected <= .05
                or window.get('qualityConfirmed') is not True or window.get('inMainSleep') is not True
                or any(window.get(k) is not False for k in ('interpolated', 'offWrist', 'motionArtifact'))):
            continue
        seen.add(start)
        accepted.append((start, value))
    accepted.sort()
    nonoverlap = []
    for item in accepted:
        if not nonoverlap or item[0] >= nonoverlap[-1][0] + 300:
            nonoverlap.append(item)
    return {**metadata, 'aggregation': 'median_5min_windows',
            'valueMs': median([r[1] for r in nonoverlap]) if nonoverlap else None,
            'validMinutes': len(nonoverlap) * 5, 'qualityConfirmed': bool(nonoverlap)}


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if isfinite(value) else None


def valid_night(row):
    if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip() for k in IDENTITY):
        return False
    if row['metric'] not in ('RMSSD', 'SDNN') or row['aggregation'] not in ('verified_nightly_summary', 'median_5min_windows'):
        return False
    value, valid, sleep = (number(row.get(k)) for k in ('valueMs', 'validMinutes', 'sleepMinutes'))
    return (value is not None and value > 0 and valid is not None and sleep is not None
            and 0 < sleep <= 1440 and 60 <= valid <= sleep and valid / sleep >= .5
            and row.get('qualityConfirmed') is True and row.get('sourceVerified') is True
            and not any(row.get(k) is not False for k in ('proxy', 'interpolated', 'duplicate', 'offWrist', 'motionArtifact')))


def percentile(values, fraction):
    ordered = sorted(values)
    pos = (len(ordered) - 1) * fraction
    low = int(pos)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (pos - low)


def calculate(selected_date, rows):
    day = date.fromisoformat(selected_date)
    if day.isoformat() != selected_date:
        raise ValueError('Expected YYYY-MM-DD')
    start = day - timedelta(days=28)
    # Latest revision must be resolved by repository, not by maximizing HRV quality/value.
    by_date = {}
    conflicts = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            record_date = date.fromisoformat(row.get('date', ''))
        except (ValueError, TypeError):
            continue
        if record_date.isoformat() != row['date'] or not start <= record_date <= day:
            continue
        if row['date'] in by_date:
            conflicts.add(row['date'])
        by_date[row['date']] = row
    for key in conflicts:
        by_date.pop(key, None)
    current = by_date.get(selected_date)
    current_valid = valid_night(current)
    latest = current if current_valid else next((r for _, r in sorted(by_date.items(), reverse=True) if valid_night(r)), None)
    identity = tuple(latest[k] for k in IDENTITY) if latest else None
    eligible = [r for key, r in by_date.items() if key < selected_date and valid_night(r)
                and identity is not None and tuple(r[k] for k in IDENTITY) == identity]
    eligible.sort(key=lambda r: r['date'])
    recent = [r for r in eligible if r['date'] >= (day - timedelta(days=7)).isoformat()]
    established = len(eligible) >= 14 and len(recent) >= 3
    base = median([r['valueMs'] for r in eligible]) if established else None
    # Recent trend includes selected night, but baseline never does.
    trend = [r for key, r in by_date.items() if (day - timedelta(days=6)).isoformat() <= key <= selected_date
             and valid_night(r) and identity is not None and tuple(r[k] for k in IDENTITY) == identity]
    return {'ruleVersion': VERSION, 'date': selected_date, 'timezone': 'Asia/Shanghai',
            'status': 'quality_unconfirmed' if not current_valid else 'ready' if established else 'building',
            'windowStart': start.isoformat(), 'windowEnd': (day - timedelta(days=1)).isoformat(),
            'validNights': len(eligible), 'requiredNights': 14, 'recentValidNights': len(recent),
            'currentValueMs': current['valueMs'] if current_valid else None,
            'currentRecordVersion': current.get('version') if current_valid else None,
            'referenceMs': base, 'p25Ms': percentile([r['valueMs'] for r in eligible], .25) if established else None,
            'p75Ms': percentile([r['valueMs'] for r in eligible], .75) if established else None,
            'differencePercent': round((current['valueMs'] - base) / base * 100) if base and current_valid else None,
            'trend7MedianMs': median([r['valueMs'] for r in trend]) if len(trend) >= 4 else None,
            'trendValidNights': len(trend), 'identity': dict(zip(IDENTITY, identity)) if identity else None,
            'evidence': [{'date': r['date'], 'version': r.get('version'), 'source': r['source']} for r in eligible]}
