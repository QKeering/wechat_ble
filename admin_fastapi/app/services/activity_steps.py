"""Explicit RW hourly increments; unmarked/L19 records remain cumulative."""
from collections import defaultdict

RW_HOURLY = "rw_device_hour_increment"


def activity_steps(rows):
    devices = defaultdict(list)
    for row in rows:
        if row.get("step_count") is not None:
            devices[str(row.get("device_mac") or "").upper()].append(row)
    events = []
    has_rw = False
    for device, samples in devices.items():
        hourly = [r for r in samples if r.get("step_count_source") == RW_HOURLY]
        has_rw = has_rw or bool(hourly)
        if hourly:
            # Retransmission of an hour replaces that hour; never adds it twice.
            buckets = {}
            for row in sorted(hourly, key=lambda r: (str(r["record_time"]), r.get("id") or 0)):
                buckets[str(row["record_time"])[:13]] = row
            running = 0
            for _, row in sorted(buckets.items()):
                running += max(0, int(row["step_count"]))
                events.append((str(row["record_time"]), device, row.get("id") or 0, running))
        else:
            running = 0
            for row in sorted(samples, key=lambda r: (str(r["record_time"]), r.get("id") or 0)):
                running = max(0, int(row["step_count"]))
                events.append((str(row["record_time"]), device, row.get("id") or 0, running))
    totals = {}
    points = {}
    for timestamp, device, _, value in sorted(events):
        totals[device] = value
        # Preserve the existing MAX convention between devices, not SUM.
        points[timestamp[11:16]] = round(max(totals.values()) * 0.04, 2)
    return {"total": max(totals.values(), default=0), "has_rw": has_rw,
            "calories": [{"time": time, "value": value} for time, value in points.items()]}
