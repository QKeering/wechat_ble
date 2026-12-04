"""Public native-customer-service destination, independent of ordinary support QR."""
import re


def connection(corp_id: str, kf_url: str) -> dict:
    corp_id, kf_url = corp_id.strip(), kf_url.strip()
    # A destination must not contain identity, tickets, arbitrary redirects or health data.
    ready = bool(re.fullmatch(r"ww[a-zA-Z0-9]{8,64}", corp_id) and
                 re.fullmatch(r"https://work\.weixin\.qq\.com/kfid/[a-zA-Z0-9_-]+", kf_url))
    return {
        "state": "configured" if ready else "not_configured",
        "corpId": corp_id if ready else "",
        "url": kf_url if ready else "",
        "accountAssociation": "not_verified",
        "healthSharing": False,
        "subscription": "not_requested",
        "delivery": "unknown",
    }
