"""Qwen-VL assisted INDICAID MENO-PHASE strip reading.

The source image is held in memory and is not persisted. The model may extract
visible lines and printed reference labels, while product rules constrain the
user-facing interpretation. Output is decision support, never a diagnosis.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

from app.core.config import settings


MAX_IMAGE_BYTES = 10 * 1024 * 1024
SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
RELEASE = "indicaid-meno-phase-20261014.1"


class TestStripRecognitionError(RuntimeError):
    pass


def _mime_type(content_type: str | None, filename: str | None) -> str:
    supplied = (content_type or "").lower().split(";", 1)[0].strip()
    if supplied in SUPPORTED_MIME_TYPES:
        return supplied
    suffix = (filename or "").lower().rsplit(".", 1)[-1]
    return {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(suffix, "")


def _validate(content: bytes, content_type: str | None, filename: str | None) -> str:
    if not content:
        raise TestStripRecognitionError("请选择试纸照片后再识别。")
    if len(content) > MAX_IMAGE_BYTES:
        raise TestStripRecognitionError("图片不能超过10MB，请压缩或重新拍摄。")
    mime = _mime_type(content_type, filename)
    if not mime:
        raise TestStripRecognitionError("仅支持 JPG、PNG 或 WEBP 图片。")
    return mime


PROMPT = """你是相达生物 INDICAID MENO-PHASE 家用试纸的严格图像判读助手。只读取照片中可见的试纸、线条和印刷参照，不得猜测。

产品资料边界：
1. FSH 是尿液定性检测，用于辅助评估卵巢功能和绝经状态；盒上要求两次尿液测试相隔一周，每次采样后等待10分钟判读。
2. AMH 是指尖血半定量检测，用于辅助评估卵巢储备；应在第二次FSH测试同日进行，加2滴缓冲液，15分钟后判读。
3. FSH升高仅提示身体可能进入更年期相关阶段；AMH反映卵巢储备水平。两者均不能单独诊断更年期、疾病或生育能力。

任务：识别照片属于 FSH、AMH 或 unknown；判断控制线是否有效、图像是否足以判读。只有照片内的产品标识、线条位置和参照标尺足够明确时才给具体类别。不得用通用医学知识补造阈值。AMH若未同时拍到可辨认的盒内参照标尺或数码流程给出的参照，不得猜具体区间，conclusionCode 必须为 amh_reference_required。FSH若无法可靠确认控制线和测试线对应关系，也必须返回 uncertain。图片不是该产品或超出规定判读时间的信息缺失时，应提示复拍/核对。

只返回 JSON 对象，不要 Markdown：
{
  "testType":"fsh|amh|unknown",
  "valid":true,
  "conclusionCode":"fsh_high|fsh_low|amh_low|amh_typical|amh_high|amh_reference_required|invalid|uncertain",
  "conclusion":"简短结论",
  "observed":"说明实际看见的控制线、测试线或参照区域",
  "confidence":0,
  "qualityIssues":[],
  "nextStep":"下一步操作"
}
confidence 为0到100整数。"""


def _extract_json(body: str) -> dict[str, Any]:
    data = json.loads(body)
    choices = data.get("choices") or []
    content = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    if isinstance(content, list):
        content = "".join(str(item.get("text") or "") for item in content if isinstance(item, dict))
    raw = str(content).strip()
    if raw.startswith("```"):
        raw = raw[3:].strip()
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError("result is not an object")
    return result


def recognize(content: bytes, content_type: str | None, filename: str | None) -> dict[str, Any]:
    mime = _validate(content, content_type, filename)
    api_key = (settings.ring_size_vision_api_key or settings.dashscope_api_key).strip()
    if not api_key:
        return {"status": "not_configured", "message": "试纸图像识别服务尚未配置。", "release": RELEASE}
    image_uri = f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"
    payload = {
        "model": settings.ring_size_vision_model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]}],
        "temperature": 0,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        f"{settings.ring_size_vision_base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.ring_size_vision_timeout_seconds) as response:
            parsed = _extract_json(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise TestStripRecognitionError(f"识别服务暂不可用（{exc.code}），请稍后重试。") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise TestStripRecognitionError("识别服务连接超时，请稍后重试。") from exc
    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        raise TestStripRecognitionError("识别结果格式异常，请重新拍摄后再试。") from exc

    allowed = {"fsh_high", "fsh_low", "amh_low", "amh_typical", "amh_high", "amh_reference_required", "invalid", "uncertain"}
    code = str(parsed.get("conclusionCode") or "uncertain")
    if code not in allowed:
        code = "uncertain"
    test_type = str(parsed.get("testType") or "unknown")
    if test_type not in {"fsh", "amh", "unknown"}:
        test_type = "unknown"
    confidence = max(0, min(100, int(parsed.get("confidence") or 0)))
    valid = bool(parsed.get("valid")) and code not in {"invalid", "uncertain"}
    if confidence < 70 and code not in {"invalid", "amh_reference_required"}:
        valid, code = False, "uncertain"
    return {
        "status": "recognized" if valid else "review_required",
        "testType": test_type,
        "valid": valid,
        "conclusionCode": code,
        "conclusion": str(parsed.get("conclusion") or "本次照片暂无法可靠判读。")[:160],
        "observed": str(parsed.get("observed") or "")[:240],
        "confidence": confidence,
        "qualityIssues": [str(item)[:80] for item in (parsed.get("qualityIssues") or [])[:5]],
        "nextStep": str(parsed.get("nextStep") or "请按说明书核对或重新拍摄。")[:180],
        "disclaimer": "结果仅用于依据试纸盒规则进行辅助判读，不构成诊断，也不能单独判断更年期、疾病或生育能力。",
        "provider": "dashscope",
        "model": settings.ring_size_vision_model,
        "release": RELEASE,
    }
