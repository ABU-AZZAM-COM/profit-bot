"""اختبارات محرك التحقق الآلي من الصور."""

import numpy as np
import pytest
from PIL import Image

import verification


def _sharp_image(path, size=(2200, 1500), color=(120, 140, 160), seed=7):
    """صورة بتفاصيل كافية لتكون حادة."""
    rng = np.random.default_rng(seed)
    noise = rng.integers(90, 160, size=(size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(noise).save(path)
    return path


def _blurred_image(path, size=(2200, 1500)):
    flat = np.full((size[1], size[0], 3), 130, dtype=np.uint8)
    Image.fromarray(flat).save(path)
    return path


def test_sharp_high_resolution_passes(tmp_path):
    path = _sharp_image(tmp_path / "good.jpg")
    verdict = verification.verify_image(path, points_min=1, points_max=3)
    assert verdict.passed is True
    assert verdict.score >= verification.AUTO_ACCEPT_SCORE


def test_blurred_image_is_flagged(tmp_path):
    path = _blurred_image(tmp_path / "blur.jpg")
    verdict = verification.verify_image(path, points_min=1, points_max=3)
    assert verdict.passed is False
    assert verdict.score < verification.AUTO_ACCEPT_SCORE
    assert any("حادة" in note for note in verdict.notes)


def test_low_resolution_is_flagged(tmp_path):
    rng = np.random.default_rng(3)
    small = rng.integers(90, 160, size=(200, 150, 3), dtype=np.uint8)
    path = tmp_path / "small.jpg"
    Image.fromarray(small).save(path)
    verdict = verification.verify_image(path, points_min=1, points_max=3)
    assert verdict.passed is False
    assert any("الدقة" in note for note in verdict.notes)


def test_corrupt_file_fails(tmp_path):
    path = tmp_path / "broken.jpg"
    path.write_bytes(b"not an image at all")
    verdict = verification.verify_image(path)
    assert verdict.passed is False
    assert verdict.score == 0


def test_duplicate_image_is_detected(tmp_path):
    path = _sharp_image(tmp_path / "dup.jpg")
    known = verification.perceptual_hash(path)
    verdict = verification.verify_image(path, existing_hashes=[known])
    assert verdict.passed is False
    assert any("مكررة" in note for note in verdict.notes)


def test_verification_works_on_unicode_paths(tmp_path):
    """المجلد عربي: cv2.imread يفشل معه، لذا نقرأ عبر imdecode."""
    folder = tmp_path / "مجلد عربي"
    folder.mkdir()
    path = _sharp_image(folder / "صورة.jpg")
    verdict = verification.verify_image(path, points_min=1, points_max=3)
    assert verdict.passed is True
    assert verification.perceptual_hash(path)


def test_perceptual_hash_is_stable_and_different(tmp_path):
    first = _sharp_image(tmp_path / "a.jpg", seed=7)
    second = _sharp_image(tmp_path / "b.jpg", seed=99)
    hash_a = verification.perceptual_hash(first)
    hash_b = verification.perceptual_hash(second)
    assert len(hash_a) == 16
    assert verification.hash_distance(hash_a, hash_a) == 0
    assert verification.hash_distance(hash_a, hash_b) > 6
