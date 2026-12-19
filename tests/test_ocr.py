import pytest

import ocr

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")


class FakeReader:
    def readtext(self, source, paragraph=False):
        assert isinstance(source, np.ndarray) and source.ndim == 2
        return [([[0, 0]], "Line one", 0.8), ([[0, 40]], "Line two", 0.6)]


def test_extract_text_preprocesses_and_averages(tmp_path, monkeypatch):
    path = str(tmp_path / "sheet.png")
    cv2.imwrite(path, np.full((300, 400, 3), 255, dtype=np.uint8))
    monkeypatch.setattr(ocr, "get_reader", lambda: FakeReader())

    text, confidence = ocr.extract_text(path)
    assert text == "Line one\nLine two"
    assert confidence == pytest.approx(0.7)


def test_preprocess_upscales_small_images(tmp_path):
    path = str(tmp_path / "small.png")
    cv2.imwrite(path, np.full((300, 400, 3), 255, dtype=np.uint8))
    assert ocr.preprocess(path).shape[1] == 1600


def test_unreadable_image_raises_value_error(tmp_path):
    path = tmp_path / "fake.jpg"
    path.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        ocr.preprocess(str(path))
