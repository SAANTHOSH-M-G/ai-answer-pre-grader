import pytest

import llm
import ocr

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")


def blank(tmp_path, name="sheet.png", size=(300, 400)):
    path = str(tmp_path / name)
    cv2.imwrite(path, np.full((*size, 3), 255, dtype=np.uint8))
    return path


class FakeReader:
    def readtext(self, source, paragraph=False):
        assert isinstance(source, np.ndarray) and source.ndim == 2
        return [([[0, 0]], "Line one", 0.8), ([[0, 40]], "Line two", 0.6)]


def test_easyocr_preprocesses_and_averages(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "get_reader", lambda: FakeReader())
    text, confidence = ocr.extract_text(blank(tmp_path))
    assert text == "Line one\nLine two"
    assert confidence == pytest.approx(0.7)


def test_preprocess_upscales_small_images(tmp_path):
    assert ocr.preprocess(blank(tmp_path)).shape[1] == 1600


def test_unreadable_image_raises_value_error(tmp_path):
    path = tmp_path / "fake.jpg"
    path.write_bytes(b"not an image")
    with pytest.raises(ValueError):
        ocr.preprocess(str(path))


def test_vision_sends_resized_image_and_keeps_text(tmp_path, monkeypatch):
    seen = {}

    def fake_chat(prompt, system=None, images=None, model=None):
        seen["images"] = images
        return {"text": "Q1 Integrity means data is not changed without permision.", "legibility": 0.9}

    monkeypatch.setattr(ocr, "chat_json", fake_chat)
    monkeypatch.setattr(ocr.config, "VISION_MAX_SIDE", 500)
    text, legibility = ocr.vision_transcribe(blank(tmp_path, size=(1500, 1000)))
    assert "permision" in text and legibility == pytest.approx(0.9)
    import base64
    img = cv2.imdecode(np.frombuffer(base64.b64decode(seen["images"][0]), np.uint8), cv2.IMREAD_COLOR)
    assert max(img.shape[:2]) == 500


def test_vision_unreadable_words_lower_confidence(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "chat_json", lambda *a, **k: {"text": "The [?] is [?] and [?] ok", "legibility": 0.95})
    _, legibility = ocr.vision_transcribe(blank(tmp_path))
    assert legibility < 0.5


def test_read_pages_marks_pages_and_falls_back(tmp_path, monkeypatch):
    pages = [blank(tmp_path, "a.png"), blank(tmp_path, "b.png")]

    def down(path):
        raise llm.LLMError("offline")

    monkeypatch.setattr(ocr, "vision_transcribe", down)
    monkeypatch.setattr(ocr, "extract_text", lambda path: (f"text of {path[-5:]}", 0.6))
    text, confidence, engine = ocr.read_pages(pages, engine="auto")
    assert engine == "easyocr" and "--- Page 2 ---" in text and confidence == pytest.approx(0.6)

    with pytest.raises(llm.LLMError):
        ocr.read_pages(pages, engine="vision")
