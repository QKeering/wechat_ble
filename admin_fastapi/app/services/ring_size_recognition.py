"""Automatic ring-size recognition from a single calibrated hand photo.

The client only submits a photo.  A vision model locates either a 0--5 cm
ruler span or a standard-card long edge, together with the selected finger's
width.  The server performs the physical conversion and validates the model
output before it is returned to the mini program.

The uploaded bytes are deliberately kept in memory: this feature must not
create a server-side copy of a user's hand or card photo.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import local_ring_measurement
from app.services.local_ring_measurement import LocalFingerMeasurement, LocalMeasurementError, measure_card_calibrated_finger


MAX_IMAGE_BYTES = 10 * 1024 * 1024
RING_SIZE_RECOGNITION_RELEASE = "ring-size-20261028.3"
EXPECTED_LOCAL_MEASUREMENT_RELEASE = "ring-outline-20261028.3"
RECOGNITION_FINGERPRINT = hashlib.sha256(Path(__file__).read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:12]
REFERENCE_LENGTHS_MM = {"ruler": 50.0, "card": 85.6}
# A PIP/IP knuckle is normally only modestly wider than the position where a
# ring rests.  A much larger value almost always means the vision model picked
# an adjacent finger, the thumb web, or the palm-side MCP joint.  Do not turn
# that kind of positional error into an oversized ring recommendation.
MAX_KNUCKLE_TO_WEARING_RATIO = 1.18
# Vision-provider quality values are useful as an advisory, but they are not
# accurate enough to reject an otherwise physically consistent measurement.
# Only clearly unusable photos are blocked; moderate values appear as a
# warning alongside the recommendation.
MIN_RECOGNITION_QUALITY_SCORE = 70
# Legacy heuristic, not a validated mapping from a flat finger silhouette to
# ring fit. Keep estimates explicitly provisional; never tune to a few photos
# or advertise geometric consistency as evidence of sizing accuracy.
FINGER_WIDTH_TO_RING_INNER_DIAMETER_RATIO = 0.98
# Initial shared calibration for the new card-scaled outline detector. It
# was tuned on four labelled try-on examples, not on unseen participants.
# It must remain an estimate; no image identity or supplied label is used
# during inference, and the legacy vision detector keeps its own heuristic.
LOCAL_OUTLINE_TO_RING_DIAMETER_RATIO = 0.90
# Two independent image reads must agree within roughly half of one ring-size
# step.  The former 0.4 mm allowance could still span a full size for much of
# the chart, which allowed a confident-looking but unstable recommendation.
MAX_VERIFICATION_DIAMETER_DELTA_MM = 0.2
TARGET_FINGERS = {
    "left_thumb": "左手拇指",
    "left_index": "左手食指",
    "left_middle": "左手中指",
    "left_ring": "左手无名指",
    "left_little": "左手小指",
    "right_thumb": "右手拇指",
    "right_index": "右手食指",
    "right_middle": "右手中指",
    "right_ring": "右手无名指",
    "right_little": "右手小指",
}
RING_SIZE_TABLE = (
    (6, 16.5), (7, 17.3), (8, 18.1), (9, 18.9),
    (10, 19.8), (11, 20.6), (12, 21.4), (13, 22.2),
)
SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
logger = logging.getLogger(__name__)


class RingSizeRecognitionError(RuntimeError):
    """A provider or protocol failure which is safe to show to the client."""


@dataclass(frozen=True)
class VisionMeasurement:
    usable: bool
    reference_kind: str
    reference_length_px: float
    finger_width_px: float
    knuckle_width_px: float
    finger_width_source: str
    reference_confidence: float
    finger_confidence: float
    knuckle_confidence: float
    perspective_score: float
    image_quality_score: float
    angle_difference_degrees: float
    reason: str


def _clamp(value: Any, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return low


def _number(value: Any) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0.0
    return parsed if math.isfinite(parsed) else 0.0


def _round(value: float, digits: int = 1) -> float:
    return round(value, digits)


def _mime_type(content_type: str | None, filename: str | None) -> str:
    supplied = (content_type or "").lower().split(";", 1)[0].strip()
    if supplied in SUPPORTED_MIME_TYPES:
        return supplied
    suffix = (filename or "").lower().rsplit(".", 1)[-1]
    return {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(suffix, "")


def validate_image(content: bytes, content_type: str | None, filename: str | None) -> str:
    if not content:
        raise RingSizeRecognitionError("请选择一张照片后再识别。")
    if len(content) > MAX_IMAGE_BYTES:
        raise RingSizeRecognitionError("图片不能超过10MB，请重新拍摄或压缩后再试。")
    mime_type = _mime_type(content_type, filename)
    if not mime_type:
        raise RingSizeRecognitionError("仅支持 JPG、PNG 或 WEBP 格式的照片。")
    if mime_type == "image/jpeg" and not content.startswith(b"\xff\xd8\xff"):
        raise RingSizeRecognitionError("照片文件格式无效，请重新拍摄后再试。")
    if mime_type == "image/png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RingSizeRecognitionError("照片文件格式无效，请重新拍摄后再试。")
    if mime_type == "image/webp" and (len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WEBP"):
        raise RingSizeRecognitionError("照片文件格式无效，请重新拍摄后再试。")
    return mime_type


def normalize_target_finger(value: str | None) -> tuple[str, str]:
    key = str(value or "").strip().lower()
    label = TARGET_FINGERS.get(key)
    if not label:
        raise RingSizeRecognitionError("请先选择待测的左右手和手指。")
    return key, label


def _vision_prompt(target_finger_label: str) -> str:
    return """你是严格的图像测量提取器。请只根据照片中的可见像素完成测量，绝不能根据成年人平均手指尺寸猜测。

目标：自动推荐中国大陆戒号。本次用户明确选择的待测手指是「%s」。只允许测量这根手指，照片中出现其他手指时不可改测其他手指。照片中必须同时有这根自然伸直的待测手指，以及以下任一参照物：
- 直尺 0 cm 至 5 cm 两条长刻线（referenceKind 为 ruler，真实长度 50.0 mm）；或
- 标准银行卡/信用卡的完整长边两个角点（referenceKind 为 card，真实长度 85.6 mm）。

请测量三个像素距离：referenceLengthPx 为上述参照物两端的直线像素距离；fingerWidthPx 为待测手指佩戴戒指位置的皮肤横向像素宽度；knuckleWidthPx 为同一根手指、从指尖向下数的中间指关节（拇指为指间关节）最宽处的皮肤横向像素宽度。不要测手掌根部的掌指关节、虎口、邻近手指或两指间空隙。两个手指宽度都必须垂直于同一根手指的中轴线测量。戒指必须能经过指关节，因此推荐尺寸必须采用 fingerWidthPx 与 knuckleWidthPx 中较宽的一项。不要用手指长度、指尖宽度或卡片短边代替。

待测手指未佩戴戒指是标准拍法，必须直接测量皮肤宽度（fingerWidthSource 为 skin）；不能因为照片中没有戒指而将 usable 设为 false。若待测手指已经佩戴戒指：严禁把戒指的金属外圈、外径或戒壁宽度当成 fingerWidthPx。优先测量戒指旁边清晰可见的皮肤宽度；只有清楚看见戒指内圈时，才可以测量内圈（fingerWidthSource 为 ring_inner）。若只能看见外圈，fingerWidthSource 必须为 ring_outer，usable 必须为 false。若 knuckleWidthPx 比 fingerWidthPx 大超过约 18%%，说明测点不是同一根手指的正确指关节，usable 必须为 false。

手指和标准卡片如果都平放在同一张桌面或纸张上，即使手机从斜上方拍摄，也不得仅凭透视或阴影就判断为“不在同一平面”。请优先用卡片长边和手指宽度这两条近似平行的像素线段完成比例换算。只有画面中有明确的高低错位、遮挡或无法定位待测手指时才将 usable 设为 false。若没有一个明确可用的参照物、手指未完整可见或任何数值无法从图片可靠读出，usable 必须为 false，所有像素数值填 0。

只返回一个 JSON 对象，不要 Markdown，不要解释。字段必须完整：
{
  "usable": true,
  "referenceKind": "ruler",
  "referenceLengthPx": 0,
  "fingerWidthPx": 0,
  "knuckleWidthPx": 0,
  "fingerWidthSource": "skin",
  "referenceConfidence": 0.0,
  "fingerConfidence": 0.0,
  "knuckleConfidence": 0.0,
  "perspectiveScore": 0.0,
  "imageQualityScore": 0.0,
  "angleDifferenceDegrees": 0.0,
  "reason": ""
}
confidence 和 score 范围为 0 到 1，angleDifferenceDegrees 为 0 到 90。""" % target_finger_label


class _ProviderResponseFormatError(ValueError):
    """The vision endpoint returned a successful but nonstandard body."""


def _decode_provider_response(body: str) -> dict[str, Any]:
    """Accept OpenAI-compatible JSON and the occasional SSE-formatted reply."""
    text = body.strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        events: list[dict[str, Any]] = []
        # Some compatible gateways return `data: {...}` even when stream was
        # not requested.  Retain the full events because a streamed reply can
        # split a JSON answer across multiple delta messages.
        for line in text.splitlines():
            candidate = line.strip()
            if not candidate.startswith("data:"):
                continue
            candidate = candidate[5:].strip()
            if not candidate or candidate == "[DONE]":
                continue
            try:
                event = json.loads(candidate)
                if isinstance(event, dict):
                    events.append(event)
            except json.JSONDecodeError:
                continue
        parsed = next((event for event in reversed(events) if event.get("choices")), None)
        delta_parts: list[str] = []
        for event in events:
            choices = event.get("choices") or []
            choice = choices[0] if choices and isinstance(choices[0], dict) else {}
            delta = choice.get("delta") or {}
            content = delta.get("content") if isinstance(delta, dict) else ""
            if isinstance(content, str):
                delta_parts.append(content)
        if delta_parts:
            parsed = {"choices": [{"message": {"content": "".join(delta_parts)}}]}
    if not isinstance(parsed, dict):
        raise _ProviderResponseFormatError("vision response was not a JSON object")
    return parsed


def _extract_provider_measurement(response_data: dict[str, Any]) -> dict[str, Any]:
    choices = response_data.get("choices") or []
    message = (choices[0].get("message") or {}) if choices and isinstance(choices[0], dict) else {}
    content_value = message.get("content") or ""
    if isinstance(content_value, list):
        content_value = "".join(
            str(item.get("text") or item.get("output_text") or "")
            for item in content_value
            if isinstance(item, dict)
        )
    elif isinstance(content_value, dict):
        content_value = content_value.get("text") or content_value.get("output_text") or ""
    raw = str(content_value).strip()
    if raw.startswith("```"):
        raw = raw[3:].strip()
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()
    try:
        measurement = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _ProviderResponseFormatError("vision message did not contain JSON") from exc
    if not isinstance(measurement, dict):
        raise _ProviderResponseFormatError("vision measurement was not a JSON object")
    return measurement


def _provider_response(
    content: bytes,
    mime_type: str,
    target_finger_label: str,
    recovery_instruction: str = "",
) -> dict[str, Any]:
    api_key = (settings.ring_size_vision_api_key or settings.dashscope_api_key).strip()
    if not api_key:
        return {
            "status": "pending_key",
            "message": "自动识别服务尚未配置，请联系管理员启用后再试。",
            "provider": "dashscope",
            "model": settings.ring_size_vision_model,
        }

    image_uri = f"data:{mime_type};base64,{base64.b64encode(content).decode('ascii')}"
    payload = {
        "model": settings.ring_size_vision_model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": f"{_vision_prompt(target_finger_label)}{recovery_instruction}"},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]}],
        "temperature": 0,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    url = f"{settings.ring_size_vision_base_url.rstrip('/')}/chat/completions"
    for use_json_mode in (True, False):
        request_payload = payload if use_json_mode else {key: value for key, value in payload.items() if key != "response_format"}
        request = urllib.request.Request(
            url,
            data=json.dumps(request_payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.ring_size_vision_timeout_seconds) as response:
                response_data = _decode_provider_response(response.read().decode("utf-8"))
            measurement = _extract_provider_measurement(response_data)
            break
        except urllib.error.HTTPError as exc:
            # Some compatible models reject response_format. Retry once with
            # the strict prompt only; it already requires a JSON object.
            if use_json_mode and exc.code in {400, 404, 422}:
                continue
            detail = exc.read().decode("utf-8", errors="ignore").replace("\n", " ")[:240]
            raise RingSizeRecognitionError(f"自动识别服务暂不可用（{exc.code}）：{detail}") from exc
        except urllib.error.URLError as exc:
            raise RingSizeRecognitionError("自动识别服务连接失败，请稍后重试。") from exc
        except TimeoutError as exc:
            raise RingSizeRecognitionError("自动识别耗时较长，请稍后重试。") from exc
        except _ProviderResponseFormatError as exc:
            if use_json_mode:
                continue
            raise RingSizeRecognitionError("自动识别服务响应格式异常，请稍后重试。") from exc
    else:  # pragma: no cover - both iterations either return or raise
        raise RingSizeRecognitionError("自动识别服务暂不可用，请稍后重试。")
    return {
        "status": "provider_result",
        "measurement": measurement,
        "provider": "dashscope",
        "model": settings.ring_size_vision_model,
    }


def parse_vision_measurement(payload: dict[str, Any]) -> VisionMeasurement:
    kind = str(payload.get("referenceKind") or "").strip().lower()
    finger_width_source = str(payload.get("fingerWidthSource") or "").strip().lower()
    knuckle_width_px = _number(payload.get("knuckleWidthPx"))
    usable = (
        bool(payload.get("usable"))
        and kind in REFERENCE_LENGTHS_MM
        and finger_width_source in {"skin", "ring_inner"}
        and knuckle_width_px > 0
    )
    return VisionMeasurement(
        usable=usable,
        reference_kind=kind,
        reference_length_px=_number(payload.get("referenceLengthPx")),
        finger_width_px=_number(payload.get("fingerWidthPx")),
        knuckle_width_px=knuckle_width_px,
        finger_width_source=finger_width_source,
        reference_confidence=_clamp(payload.get("referenceConfidence"), 0, 1),
        finger_confidence=_clamp(payload.get("fingerConfidence"), 0, 1),
        knuckle_confidence=_clamp(payload.get("knuckleConfidence"), 0, 1),
        perspective_score=_clamp(payload.get("perspectiveScore"), 0, 1),
        image_quality_score=_clamp(payload.get("imageQualityScore"), 0, 1),
        angle_difference_degrees=_clamp(payload.get("angleDifferenceDegrees"), 0, 90),
        reason=str(payload.get("reason") or "").strip()[:180],
    )


def _quality_score(measurement: VisionMeasurement) -> int:
    confidence = (
        measurement.reference_confidence * 0.3
        + measurement.finger_confidence * 0.25
        + measurement.knuckle_confidence * 0.25
        + measurement.perspective_score * 0.1
        + measurement.image_quality_score * 0.1
    ) * 100
    resolution_penalty = max(0, 180 - measurement.reference_length_px) / 6
    angle_penalty = max(0, measurement.angle_difference_degrees - 5) * 1.5
    return int(round(max(0, min(99, confidence - resolution_penalty - angle_penalty))))


def _nearest_ring_size(diameter_mm: float) -> tuple[int, float]:
    return min(RING_SIZE_TABLE, key=lambda item: abs(item[1] - diameter_mm))


def _looks_like_plane_false_positive(measurement: VisionMeasurement) -> bool:
    reason = measurement.reason.lower()
    return any(marker in reason for marker in ("同一平面", "一个平面", "same plane", "not planar"))


def _measurement_location_retry_message() -> str:
    return "暂时未能稳定定位待测手指和标准卡片的测量点，请调整拍摄位置后再试。"


def _should_retry_measurement(measurement: VisionMeasurement) -> bool:
    # A visible ring outer edge is a real hard stop.  All other model-side
    # failures receive one automatic, more explicit review before we ask the
    # user to take another photo.
    return not measurement.usable and measurement.finger_width_source != "ring_outer"


def _fitting_diameter_from_measurement(measurement: VisionMeasurement) -> float | None:
    """Return a comparable fitted diameter only for physically valid readings."""
    if (
        not measurement.usable
        or measurement.reference_length_px < 120
        or measurement.finger_width_px < 16
        or measurement.knuckle_width_px < 16
    ):
        return None
    reference_mm = REFERENCE_LENGTHS_MM.get(measurement.reference_kind)
    if reference_mm is None:
        return None
    wearing_width_mm = measurement.finger_width_px * reference_mm / measurement.reference_length_px
    knuckle_width_mm = measurement.knuckle_width_px * reference_mm / measurement.reference_length_px
    if not 12 <= wearing_width_mm <= 24 or not 12 <= knuckle_width_mm <= 24:
        return None
    if knuckle_width_mm / wearing_width_mm > MAX_KNUCKLE_TO_WEARING_RATIO:
        return None
    return max(wearing_width_mm, knuckle_width_mm) * FINGER_WIDTH_TO_RING_INNER_DIAMETER_RATIO


def _measurements_agree(first: VisionMeasurement, second: VisionMeasurement) -> bool:
    first_diameter = _fitting_diameter_from_measurement(first)
    second_diameter = _fitting_diameter_from_measurement(second)
    # A larger difference means the model has not consistently located the
    # same finger edges, so do not turn it into a recommendation.
    return (
        first_diameter is not None
        and second_diameter is not None
        and abs(first_diameter - second_diameter) <= MAX_VERIFICATION_DIAMETER_DELTA_MM
    )


def _inconsistent_measurement_result(
    *, provider: str, model: str, target_finger: str, target_finger_label: str
) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "calculationVersion": "knuckle-v2",
        "targetFinger": target_finger,
        "targetFingerLabel": target_finger_label,
        "status": "needs_retry",
        "message": "自动测量两次结果差异较大，未能稳定定位到同一根手指，暂不推荐戒号。",
    }


def build_measurement_result(
    measurement: VisionMeasurement,
    *,
    provider: str,
    model: str,
    target_finger: str,
    target_finger_label: str,
) -> dict[str, Any]:
    common = {
        "provider": provider,
        "model": model,
        "calculationVersion": "knuckle-v2",
        "targetFinger": target_finger,
        "targetFingerLabel": target_finger_label,
    }
    if not measurement.usable:
        if measurement.finger_width_source == "ring_outer":
            return {
                **common,
                "status": "needs_retry",
                "message": "照片中只识别到戒指外圈，外径不能代替手指或戒指内径。请露出戒指旁边的皮肤后重新拍摄。",
            }
        return {
            **common,
            "status": "needs_retry",
            "message": _measurement_location_retry_message(),
        }
    if (
        measurement.reference_length_px < 120
        or measurement.finger_width_px < 16
        or measurement.knuckle_width_px < 16
    ):
        return {
            **common,
            "status": "needs_retry",
            "message": "参照物或手指在照片中太小，靠近一些重新拍摄后再试。",
        }
    wearing_position_diameter_mm = measurement.finger_width_px * REFERENCE_LENGTHS_MM[measurement.reference_kind] / measurement.reference_length_px
    knuckle_diameter_mm = measurement.knuckle_width_px * REFERENCE_LENGTHS_MM[measurement.reference_kind] / measurement.reference_length_px
    measured_finger_width_mm = max(wearing_position_diameter_mm, knuckle_diameter_mm)
    if not 12 <= wearing_position_diameter_mm <= 24 or not 12 <= knuckle_diameter_mm <= 24:
        return {
            **common,
            "status": "needs_retry",
            "message": _measurement_location_retry_message(),
        }
    knuckle_to_wearing_ratio = knuckle_diameter_mm / wearing_position_diameter_mm
    if knuckle_to_wearing_ratio > MAX_KNUCKLE_TO_WEARING_RATIO:
        return {
            **common,
            "status": "needs_retry",
            "message": "识别到的指关节宽度与佩戴处相差过大，可能误量到掌根、虎口或相邻手指。请让待测手指伸直并从正上方重新拍摄。",
        }
    quality_score = _quality_score(measurement)
    if quality_score < MIN_RECOGNITION_QUALITY_SCORE:
        return {
            **common,
            "status": "needs_retry",
            "message": "照片过暗、模糊或参照物太小，无法可靠定位测量点。请调整光线或靠近一些后再试。",
            "qualityScore": quality_score,
        }
    fitting_diameter_mm = measured_finger_width_mm * FINGER_WIDTH_TO_RING_INNER_DIAMETER_RATIO
    ring_size, inner_diameter_mm = _nearest_ring_size(fitting_diameter_mm)
    warnings: list[str] = []
    if quality_score < 88:
        warnings.append("本次识别质量一般，建议收到戒指后先试戴确认。")
    if measurement.angle_difference_degrees > 5:
        warnings.append("拍摄角度有偏差，结果请以试戴为准。")
    if knuckle_diameter_mm > wearing_position_diameter_mm + 0.2:
        warnings.append("已按较宽的指关节换算，确保戒指能顺利戴入。")
    warnings.append("已按裸手宽度与戒指内径的试戴差异进行换算。")
    return {
        **common,
        "status": "ok",
        "message": "已自动识别，并按较宽的指关节及试戴差异换算推荐戒号。",
        "referenceKind": measurement.reference_kind,
        "ringSize": ring_size,
        "innerDiameterMm": inner_diameter_mm,
        "innerCircumferenceMm": _round(inner_diameter_mm * math.pi),
        "measuredFingerDiameterMm": _round(fitting_diameter_mm),
        "measuredFingerWidthMm": _round(measured_finger_width_mm),
        "wearingPositionDiameterMm": _round(wearing_position_diameter_mm),
        "knuckleDiameterMm": _round(knuckle_diameter_mm),
        "fittingConversionRatio": FINGER_WIDTH_TO_RING_INNER_DIAMETER_RATIO,
        "millimetersPerPixel": _round(REFERENCE_LENGTHS_MM[measurement.reference_kind] / measurement.reference_length_px, 3),
        "qualityScore": quality_score,
        "qualityLabel": "高" if quality_score >= 88 else "中",
        "warnings": warnings,
    }


def build_local_card_measurement_result(
    measurement: LocalFingerMeasurement,
    *,
    target_finger: str,
    target_finger_label: str,
) -> dict[str, Any]:
    """Build a result from one deterministic, card-calibrated local read."""
    measured_finger_width_mm = measurement.pip_width_mm
    fitting_diameter_mm = measured_finger_width_mm * LOCAL_OUTLINE_TO_RING_DIAMETER_RATIO
    # Nearest-size coverage extends half a step past the first/last centre.
    # For example, 16.47 mm belongs to size 6, whose centre is 16.5 mm.
    lower = RING_SIZE_TABLE[0][1] - (RING_SIZE_TABLE[1][1] - RING_SIZE_TABLE[0][1]) / 2
    upper = RING_SIZE_TABLE[-1][1] + (RING_SIZE_TABLE[-1][1] - RING_SIZE_TABLE[-2][1]) / 2
    if not lower <= fitting_diameter_mm <= upper:
        return {
            "status": "needs_retry", "provider": "local",
            "calculationVersion": "local-card-v3",
            "targetFinger": target_finger, "targetFingerLabel": target_finger_label,
            "failureCode": "size_out_of_range",
            "message": "本次测量超出可估算尺码范围，暂不推荐戒号。请从正上方重新拍摄；仍无法识别时请使用试戴套件确认。",
        }
    ring_size, inner_diameter_mm = _nearest_ring_size(fitting_diameter_mm)
    return {
        "provider": "local",
        "model": "mediapipe-hand-landmarker",
        "calculationVersion": "local-card-v3",
        "targetFinger": target_finger,
        "targetFingerLabel": target_finger_label,
        "status": "ok",
        "message": "已完成卡片标定与手指边缘检查。戒号为照片估算，请以试戴结果为准。",
        "referenceKind": "card",
        "ringSize": ring_size,
        "innerDiameterMm": inner_diameter_mm,
        "innerCircumferenceMm": _round(inner_diameter_mm * math.pi),
        "measuredFingerDiameterMm": _round(fitting_diameter_mm),
        "measuredFingerWidthMm": _round(measured_finger_width_mm),
        "knuckleDiameterMm": _round(measured_finger_width_mm),
        "fittingConversionRatio": LOCAL_OUTLINE_TO_RING_DIAMETER_RATIO,
        "warnings": ["照片只能测量手指横向宽度，无法测得完整周长；估算戒号可能存在偏差，请勿仅凭此结果购买。"],
        "requiresTryOn": True,
    }


def _local_measurement_retry_details(error: LocalMeasurementError, target_finger_label: str) -> tuple[str, str]:
    """Convert local detector errors into a safe, actionable client response.

    The raw exception is intentionally not exposed: it can change with the
    vision runtime and is not useful to a person taking a photo.  The stable
    code is recorded with the request result so operations can group failures
    without retaining the uploaded hand/card image.
    """
    reason = str(error)
    if "标定比例不稳定" in reason:
        return ("calibration_unstable", "暂时无法稳定确定照片中的尺寸比例。请将卡片靠近待测手指、平放桌面，从正上方重新拍摄。")
    if "测量不稳定" in reason:
        return ("finger_measurement_unstable", "手指边缘不清晰或有阴影。请将五指自然分开，在光线均匀处从正上方重新拍摄。")
    if "大面积深色杂物" in reason:
        return (
            "scene_cluttered",
            "画面含有键盘等大面积杂物，无法稳定标定。请只保留待测手和一张完整标准卡片，在浅色纯色桌面从正上方重拍。",
        )
    if "透视角度过大" in reason:
        return (
            "card_perspective_excessive",
            "标准卡片拍摄角度过大，无法稳定标定。请让手和卡片平放在同一桌面，并从正上方重拍。",
        )
    if "标准卡片" in reason:
        return (
            "card_not_found",
            "未识别到完整标准卡片。请让卡片四个角和最长边完整入镜，避免被手指或其他物品遮挡。",
        )
    if "手部识别模型" in reason:
        return (
            "model_unavailable",
            "戒号识别服务正在初始化，请稍后重试。",
        )
    if "稳定识别" in reason:
        return (
            "target_hand_not_found",
            f"未稳定识别到已选择的{target_finger_label}。请让该手手背朝上、五指自然分开后重拍。",
        )
    if "皮肤边缘" in reason or "手指边缘" in reason:
        return (
            "finger_edge_not_found",
            f"已识别到手和卡片，但未稳定定位{target_finger_label}关节处的皮肤边缘。请在明亮处把手背摊平后重拍。",
        )
    if "照片中太小" in reason:
        return (
            "finger_too_small",
            f"{target_finger_label}在照片中太小，无法可靠测量。请让手和卡片靠近镜头、完整入镜后重拍。",
        )
    if "可信范围" in reason:
        return (
            "measurement_out_of_range",
            "本次照片中疑似混入键盘、纸张格线或其他物品，参照物可能不是标准卡片。请让画面只保留手和完整标准卡片，在纯色桌面平放后重拍。",
        )
    if "照片无法读取" in reason:
        return (
            "image_decode_failed",
            "照片读取失败，请重新拍摄后再试。",
        )
    return (
        "measurement_unavailable",
        "本次照片的有效测量点不足，暂不能可靠推荐戒号。请让所选手指和完整标准卡片清晰入镜后重拍。",
    )


def recognition_runtime_details() -> dict[str, Any]:
    return {
        "recognitionRelease": RING_SIZE_RECOGNITION_RELEASE,
        "recognitionFingerprint": RECOGNITION_FINGERPRINT,
        "measurementRelease": getattr(local_ring_measurement, "LOCAL_MEASUREMENT_RELEASE", "legacy"),
        "measurementFingerprint": getattr(local_ring_measurement, "LOCAL_MEASUREMENT_FINGERPRINT", "unknown"),
        "measurementRuntime": {
            "opencv": local_ring_measurement.cv2.__version__,
            "mediapipe": local_ring_measurement.mp.__version__,
        },
    }


def recognize(content: bytes, content_type: str | None, filename: str | None, target_finger: str) -> dict[str, Any]:
    target_finger, target_finger_label = normalize_target_finger(target_finger)
    validate_image(content, content_type, filename)
    runtime = recognition_runtime_details()
    # Returned only in the authenticated recognition response / owner record;
    # do not send image identity or contents to the shared debug-log endpoint.
    runtime.update(inputBytes=len(content), inputFingerprint=hashlib.sha256(content).hexdigest()[:12])
    if runtime["measurementRelease"] != EXPECTED_LOCAL_MEASUREMENT_RELEASE:
        return {
            **runtime, "status": "needs_retry", "provider": "local",
            "calculationVersion": "local-card-v3",
            "targetFinger": target_finger, "targetFingerLabel": target_finger_label,
            "failureCode": "algorithm_version_mismatch",
            "message": "识别服务正在更新，本次暂不推荐戒号，请稍后重试。",
        }
    try:
        measurement = measure_card_calibrated_finger(content, target_finger)
    except LocalMeasurementError as exc:
        failure_code, message = _local_measurement_retry_details(exc, target_finger_label)
        failure_details = getattr(exc, "diagnostics", {})
        # Log only a stable failure category and byte count.  Never persist or
        # log the uploaded photo itself.
        logger.warning("ring-size-local-measurement-retry code=%s bytes=%s diagnostics=%s", failure_code, len(content), failure_details)
        return {
            **runtime,
            "provider": "local",
            "model": "mediapipe-hand-landmarker",
            "calculationVersion": "local-card-v3",
            "targetFinger": target_finger,
            "targetFingerLabel": target_finger_label,
            "status": "needs_retry",
            "failureCode": failure_code,
            "failureDetails": failure_details,
            "message": message,
        }
    result = build_local_card_measurement_result(
        measurement,
        target_finger=target_finger,
        target_finger_label=target_finger_label,
    )
    result.update(runtime)
    return result
