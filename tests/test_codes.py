"""اختبارات توليد باركود QR لعرضه في «حسابي»."""

import cv2
import numpy as np

import codes

CODE = "67a498f1c6af4bc88c483a91132f22db"


def test_qr_is_generated(tmp_path):
    path = tmp_path / "qr.png"
    assert codes.encode_qr(CODE, path) is not None
    assert path.exists()
    image = cv2.imread(str(path))
    assert image is not None
    assert image.shape[0] > 100, "الباركود يجب أن يكون كبيراً بما يكفي للقراءة"


def test_qr_contains_the_account_code(tmp_path):
    """نتحقق أن الباركود يحمل الكود نفسه (قراءة QR قياسية للتحقق فقط)."""
    path = tmp_path / "qr.png"
    codes.encode_qr(CODE, path)
    image = cv2.imread(str(path))
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
    assert text == CODE


def test_qr_written_to_unicode_path(tmp_path):
    """مسار المجلد عربي: cv2.imwrite يفشل معه، لذا نكتب عبر imencode."""
    folder = tmp_path / "مجلد عربي"
    path = folder / "qr.png"
    assert codes.encode_qr(CODE, path) is not None
    assert path.exists()
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image is not None


def test_qr_has_a_white_border(tmp_path):
    path = tmp_path / "qr.png"
    codes.encode_qr(CODE, path, scale=8, border=4)
    image = cv2.imread(str(path))
    assert (image[0, :] == 255).all(), "يجب أن تكون هناك هامشة بيضاء حول الرمز"
