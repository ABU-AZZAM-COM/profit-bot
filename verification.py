"""التحقق الآلي من الصور قبل احتساب النقاط.

يفحص الصورة آلياً (سلامة الملف، الدقة، الحدّة، الإضاءة، نسبة الأبعاد، التكرار)
ويعطي درجة من 100 مع ملاحظات. الصور الجيدة تُعتمد تلقائياً، وما دون ذلك
يُرسل للمراجعة اليدوية في لوحة الإدارة.
"""

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

# عتبات الجودة
MIN_BLUR_VARIANCE = 40.0
MIN_BRIGHTNESS = 14
MAX_BRIGHTNESS = 242
MAX_ASPECT = 3.0
DUPLICATE_DISTANCE = 6

AUTO_ACCEPT_SCORE = 75


@dataclass
class Verdict:
    passed: bool
    score: int
    notes: list[str] = field(default_factory=list)

    @property
    def note_text(self) -> str:
        return " · ".join(self.notes)


def read_image(path: str | Path):
    """قراءة الصورة بطريقة تعمل مع المسارات التي فيها حروف غير إنجليزية."""
    try:
        buffer = np.frombuffer(Path(path).read_bytes(), dtype=np.uint8)
        return cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    except Exception:
        return None


def perceptual_hash(path: str | Path) -> str:
    """بصمة إدراكية بسيطة (dHash) لكشف الصور المكررة."""
    try:
        image = read_image(path)
        if image is None:
            return ""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
        difference = resized[:, 1:] > resized[:, :-1]
        bits = "".join("1" if bit else "0" for bit in difference.flatten())
        return f"{int(bits, 2):016x}"
    except Exception:
        return ""


def hash_distance(first: str, second: str) -> int:
    if not first or not second:
        return 99
    return bin(int(first, 16) ^ int(second, 16)).count("1")


def verify_image(
    path: str | Path,
    *,
    points_min: int = 1,
    points_max: int = 1,
    existing_hashes: list[str] | None = None,
) -> Verdict:
    """يفحص الصورة ويعيد الحكم (passed/score/notes)."""
    notes: list[str] = []
    score = 100
    path = Path(path)

    image = read_image(path)
    if image is None:
        return Verdict(False, 0, ["الملف تالف أو غير قابل للقراءة"])

    height, width = image.shape[:2]
    edge = max(width, height)

    # الدقة
    if points_max > points_min:
        if edge >= 1920:
            pass
        elif edge >= 1280:
            score -= 10
            notes.append("الدقة متوسطة")
        else:
            score -= 35
            notes.append("الدقة منخفضة")
    elif edge < 480:
        score -= 30
        notes.append("الدقة منخفضة")

    # الحدّة
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if sharpness < MIN_BLUR_VARIANCE:
        score -= 40
        notes.append("الصورة غير حادة (ضبابية)")

    # الإضاءة
    brightness = float(gray.mean())
    if brightness < MIN_BRIGHTNESS:
        score -= 20
        notes.append("الإضاءة منخفضة جداً")
    elif brightness > MAX_BRIGHTNESS:
        score -= 20
        notes.append("الإضاءة عالية جداً (مشبعة)")

    # نسبة الأبعاد
    if height and width:
        aspect = max(width, height) / min(width, height)
        if aspect > MAX_ASPECT:
            score -= 10
            notes.append("نسبة أبعاد غير اعتيادية")

    # التكرار
    if existing_hashes:
        current = perceptual_hash(path)
        for known in existing_hashes:
            if current and hash_distance(current, known) <= DUPLICATE_DISTANCE:
                return Verdict(False, 0, ["الصورة مكررة"])

    score = max(0, min(100, score))
    return Verdict(score >= AUTO_ACCEPT_SCORE, score, notes)
