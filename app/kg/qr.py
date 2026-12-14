"""QR codes per approved record. The code encodes a URL with a stable token; the
token resolves to the record's current approved version at access time."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

DEFAULT_BASE_URL = "http://localhost:8501/"


def qr_url(token: str, base_url: str = DEFAULT_BASE_URL) -> str:
    return f"{base_url}?qr={token}"


def make_qr_png(token: str, path: str | Path, base_url: str = DEFAULT_BASE_URL) -> str:
    import qrcode
    url = qr_url(token, base_url)
    img = qrcode.make(url, box_size=8, border=4)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path))
    return url


def decode_qr_png(path: str | Path) -> str | None:
    """Decode a QR image with OpenCV (independent of the generator)."""
    import cv2
    img = cv2.imread(str(path))
    if img is None:
        return None
    data, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return data or None


def token_from_url(url: str) -> str | None:
    q = parse_qs(urlparse(url).query)
    v = q.get("qr")
    return v[0] if v else None
