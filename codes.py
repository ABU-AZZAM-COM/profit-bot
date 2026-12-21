"""توليد باركود QR لعرض حساب المستخدم داخل «حسابي».

ملاحظة: باركود شام كاش ليس QR قياسياً، لذلك لا نحاول قراءته. المستخدم
يرسل **نص** الكود (32 خانة) كما يظهر أسفل الرمز في التطبيق، والبوت يتحقق
منه عبر `wallets.validate`.
"""

import logging
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("codes")


def encode_qr(data: str, path: Path, scale: int = 10, border: int = 4) -> Path | None:
    """يكتب data كصورة QR ويعيد مسارها (أو None عند الفشل)."""
    try:
        encoder = cv2.QRCodeEncoder.create()
        matrix = encoder.encode(data)
        if matrix is None:
            return None
        enlarged = np.kron(matrix, np.ones((scale, scale), dtype=matrix.dtype))
        size = enlarged.shape[0]
        frame = np.full(
            (size + 2 * border * scale, size + 2 * border * scale), 255, dtype=enlarged.dtype
        )
        frame[border * scale : border * scale + size, border * scale : border * scale + size] = enlarged
        path.parent.mkdir(parents=True, exist_ok=True)
        # imwrite يفشل مع المسارات التي فيها حروف غير إنجليزية (المجلد عربي)،
        # لذلك نرمّز الصورة في الذاكرة ونكتبها بايثون.
        ok, buffer = cv2.imencode(".png", frame)
        if not ok:
            return None
        path.write_bytes(buffer.tobytes())
        log.info("QR written: %s (%dx%d)", path, frame.shape[0], frame.shape[1])
        return path
    except Exception as error:  # pragma: no cover - يعتمد على OpenCV
        log.warning("تعذّر توليد QR: %s", error)
        return None
