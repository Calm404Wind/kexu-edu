"""Only generated test text is sent to the local Windows OCR engine."""
from io import BytesIO
import os
from pathlib import Path
import subprocess

import pytest
from PIL import Image, ImageDraw, ImageFont

from engine import ScheduleError
import paper_ocr


def image(text=None):
    canvas = Image.new("RGB", (900, 190), "white")
    if text:
        font_path = Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"
        if not font_path.exists():
            pytest.skip("需微軟雅黑字型產生文字辨識測試圖")
        font = ImageFont.truetype(str(font_path), 78)
        ImageDraw.Draw(canvas).text((34, 36), text, font=font, fill="black")
    data = BytesIO()
    canvas.save(data, "JPEG")
    return data.getvalue()


def test_invalid_input(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("invalid data launched child process")
    monkeypatch.setattr(subprocess, "run", unexpected)
    with pytest.raises(ScheduleError):
        paper_ocr.recognize(image(), "unknown")
    with pytest.raises(ScheduleError):
        paper_ocr.recognize(b"\xff\xd8\xffbad\xff\xd9", "en-US")


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_timeout_and_busy(monkeypatch):
    jpeg = image()

    def simulate(args, **kwargs):
        assert kwargs["input"] == jpeg and kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
        with pytest.raises(ScheduleError) as waiting:
            paper_ocr.recognize(jpeg, "en-US")
        assert waiting.value.status == 429
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", simulate)
    for _ in range(2):
        with pytest.raises(ScheduleError) as failure:
            paper_ocr.recognize(jpeg, "en-US")
        assert failure.value.status == 504


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
@pytest.mark.parametrize("language,text", [("zh-Hans-CN", "教师工资 3890"),
                                           ("zh-Hant-TW", "教師工資 3580"),
                                           ("en-US", "PAYROLL 1250")])
def test_local_languages(language, text):
    try:
        result = paper_ocr.recognize(image(text), language)
    except ScheduleError as error:
        if "尚未安裝" in error.message:
            pytest.skip("未安裝此 Windows 語言包")
        raise
    assert text.replace(" ", "") in "".join(result).replace(" ", "")
