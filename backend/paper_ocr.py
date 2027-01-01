"""On-device Windows OCR for the normalized JPEG produced by form_files.photo."""
import json
from io import BytesIO
import os
from pathlib import Path
import subprocess
import threading

from PIL import Image
from engine import ScheduleError

_slot = threading.BoundedSemaphore(1)
_script = Path(__file__).resolve().with_suffix(".ps1")
_languages = ("zh-Hans-CN", "zh-Hant-TW", "en-US")


def recognize(jpeg: bytes, lang: str) -> list[str]:
    if lang not in _languages:
        raise ScheduleError("請選擇繁體中文、簡體中文或英文。")
    if (not isinstance(jpeg, bytes) or not jpeg.startswith(b"\xff\xd8\xff")
            or not jpeg.endswith(b"\xff\xd9") or len(jpeg) > 20 * 1024 * 1024):
        raise ScheduleError("請先上傳有效的紙本照片。")
    try:
        with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
            if max(image.size) > 3500 or image.mode != "RGB":
                raise ValueError()
            image.verify()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ScheduleError("請先上傳有效的紙本照片。") from None
    if os.name != "nt":
        raise ScheduleError("此主機不支援 Windows 離線文字辨識，請手動補錄。", 503)
    if not _slot.acquire(blocking=False):
        raise ScheduleError("另一張紙本正在辨識，請稍後重試。", 429)
    try:
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        # Do not forward database settings, tokens or the attachment as command arguments.
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA",
                                          "APPDATA", "USERPROFILE", "ProgramFiles") if k in os.environ}
        proc = subprocess.run(
            [str(exe), "-NoProfile", "-NonInteractive", "-NoLogo", "-ExecutionPolicy", "Bypass",
             "-File", str(_script), "-Language", lang],
            input=jpeg, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=25, check=False)
        if proc.returncode == 12:
            raise ScheduleError("Windows 尚未安裝所選語言的文字辨識套件，請更換語言或手動補錄。", 503)
        if proc.returncode or len(proc.stdout) > 1024 * 1024:
            raise ValueError()
        lines = json.loads(proc.stdout.decode("utf-8-sig"))
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError()
        return [line.strip() for line in lines if line.strip()]
    except subprocess.TimeoutExpired:
        raise ScheduleError("文字辨識逾時，請縮小照片或手動補錄。", 504) from None
    except (OSError, KeyError, ValueError):
        raise ScheduleError("Windows 離線辨識失敗，請換一張照片或手動補錄。", 503) from None
    finally:
        _slot.release()
