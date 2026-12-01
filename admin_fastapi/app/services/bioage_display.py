"""Present valid upstream age results without calendar-age adjustment."""
from copy import deepcopy
from math import isfinite


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value >= 0


def present(report):
    result = deepcopy(report)
    if result.get("isDemo") or result.get("dataKind") == "synthetic":
        return result
    raw = result.get("rawBiologicalAge", result.get("biologicalAge"))
    actual = result.get("actualAge")
    result["rawBiologicalAge"] = raw
    displayed = raw if result.get("safeToDisplay") is True and number(raw) else None
    result["biologicalAge"] = displayed
    result["ageGap"] = round(displayed - actual, 1) if displayed is not None and number(actual) else None
    result["displayAdjusted"] = False
    result.pop("displayPolicy", None)
    result.pop("displayLabel", None)
    points = []
    for point in result.get("ppgHistory", []):
        point = dict(point)
        value = point.get("rawValue", point.get("value"))
        point["rawValue"] = value
        point["value"] = value if number(value) else None
        point.pop("displayPolicy", None)
        points.append(point)
    result["ppgHistory"] = points
    return result
