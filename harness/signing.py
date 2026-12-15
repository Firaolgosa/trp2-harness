"""Standard Webhooks signing: v1,<base64 HMAC-SHA256("<id>.<ts>.<body>")> keyed by the whsec_ secret."""
import base64, hashlib, hmac, time

TOLERANCE_S = 300


def _key(secret: str) -> bytes:
    s = secret[len("whsec_"):] if secret.startswith("whsec_") else secret
    try:
        return base64.b64decode(s)
    except Exception:
        return s.encode()


def sign(secret: str, msg_id: str, ts: str, body: bytes) -> str:
    mac = hmac.new(_key(secret), f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


def verify(secret: str, headers: dict, body: bytes, now: float = None) -> str:
    """Return the webhook-id if valid, else raise ValueError."""
    h = {k.lower(): v for k, v in headers.items()}
    msg_id, ts, sigs = h.get("webhook-id"), h.get("webhook-timestamp"), h.get("webhook-signature", "")
    if not (msg_id and ts and sigs):
        raise ValueError("missing webhook headers")
    if abs((now or time.time()) - int(ts)) > TOLERANCE_S:
        raise ValueError("timestamp outside tolerance")
    expected = sign(secret, msg_id, ts, body).split(",", 1)[1]
    for s in sigs.split():
        if "," in s and hmac.compare_digest(s.split(",", 1)[1], expected):
            return msg_id
    raise ValueError("bad signature")
