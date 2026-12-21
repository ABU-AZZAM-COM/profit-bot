"""احتساب نقاط الصورة حسب دقتها (ضمن مدى النوع المحدد)."""

from pathlib import Path

from config import HIGH_RES_EDGE, MID_RES_EDGE


def image_edge(path: str | Path) -> int:
    """أطول ضلع للصورة بالبكسل (0 إذا تعذّر الفتح)."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            return max(image.size)
    except Exception:
        return 0


def score_points(path: str | Path, points_min: int, points_max: int) -> int:
    """النقاط حسب الدقة: الدقة العالية = الحد الأعلى، والمتوسطة = الوسط."""
    points_min = max(0, int(points_min))
    points_max = max(points_min, int(points_max))
    if points_max == points_min:
        return points_min
    edge = image_edge(path)
    if edge >= HIGH_RES_EDGE:
        return points_max
    if edge >= MID_RES_EDGE:
        return round((points_min + points_max) / 2)
    return points_min
