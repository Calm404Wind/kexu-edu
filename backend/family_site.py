"""Read-only adapter for the local prospectus. The CMS itself is never mounted."""
import hashlib
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response


router = APIRouter(prefix="/family", include_in_schema=False)
_HERE = Path(__file__).resolve()
_SITE = _HERE.parents[2] / "浩博教育_官網後臺_班型與課表版" / "後台程式"
_PUBLIC = _SITE / "public"
_LOCAL = _HERE.with_suffix("")

# Active content shares an origin with staff pages. Pin the reviewed files,
# ignoring platform line endings. Recheck the adaptations before changing pins.
_REVIEWED = {
    "admissions.css": "403d9672caf20761b75419eed5b411c57b8d86bf12f44ac4bd0cbb58d0217fd9",
    "admissions.js": "f60d26d2a21d29c492155610c7730025f45d3af5e9846ce4dc0f73fe8b206ffa",
    "assets/haobo.svg": "8063df29e2c783ec08db480c0b0dc69922d5a29d70e34457485818b4fe46e19f",
    "campus.html": "076e98d27107b7b004e99c32d0e11cf32ccf95dfd8000360cbc2df98757de2de",
    "campus.js": "9adc10859765f655e2e946d658eea453c03d4d796615b5163b4a2e468b82cf88",
    "consult.html": "fb641f62f8a5753c2df3aff4b68c9128e64616fab8bd7b817f73668fafccf117",
    "edition.css": "1a01b86c2ed6cd9973fa956921020af4b137fffc7aeec112717e4ab8c1774f51",
    "favicon.svg": "e6d2e59b7b5bbb0342e0fb496dfc262decbfe4426bbb7b047aec8d467d1dc6f7",
    "gaokao.html": "58b2d12f99381fcc2ccba7b844d3c7e2cbed4cfcf8b0b8379fe0a9a749fcdc59",
    "handbook.js": "c32ed87156690119ec735778f6273d4cf3bfb4be5cc3bd06ed184cf8d12404bf",
    "index.html": "9970d10258ea8fcd22b8f893ab15b8074a703f604b1f2e54ac289ea3ea3e7536",
    "learning.html": "562c6cc17dc4d744c01b137aefa17dc6760d7453832baf28c268ad00c022f4c2",
    "main.js": "e97d331f70831c1c59f70b27ecf65f6aabffa7afb9be5e123fddd43e12f3cdb9",
    "print.css": "df00ecdc56a47d7509934547b7c4654b4afa0ca77e517cd9484a0d6ed3a6c2bd",
    "print.html": "7fad488354452e93df3307ae71f8e918ef6a61c18a2ea16075fe82a69a5ce3fc",
    "print.js": "a7b60da8a5ca82361138039301fb2f7ab187102c69916498da2ee734549b64e4",
    "programs.js": "7686d3547c7177d2e190eb152501c19e41233c8600a433fd1516db98764ab265",
    "questions.js": "68727cd11e3bd0bee7a526aa88fa5ed968bb8caa9d7598b2f8a07a35f48bf128",
    "site.css": "af777606be6ca9add7a1f589904b5a9134f2271acd9fa7856db441c2ca320f8f",
    "zhongkao.html": "5f366026525564c57f5c3d8610adadb4b34063216829fa204ae5cf6c12fa9dca",
}
_MEDIA = {
    ".css": "text/css", ".js": "text/javascript", ".html": "text/html",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".png": "image/png",
    ".woff2": "font/woff2", ".txt": "text/plain",
}
_ASSETS = ("assets/arrival.png", "assets/class.webp", "assets/desk.webp",
           "assets/morning.webp", "assets/serif.woff2", "assets/OFL.txt")
_EXTRAS = ("family-nav.js", "family-request.js", "family-request.css")


def _read(path: Path) -> bytes:
    if path.resolve(strict=True) != path or path.stat().st_size > 1_100_000:
        raise ValueError("Unsupported local file")
    return path.read_bytes()


def _reviewed(name: str) -> str:
    text = _read(_PUBLIC / name).decode("utf-8-sig").replace("\r\n", "\n")
    if hashlib.sha256(text.encode()).hexdigest() != _REVIEWED[name]:
        raise ValueError("Prospectus version mismatch")
    return text


def content() -> dict:
    """Only decode the original JSON literal, never execute CMS code."""
    raw = _read(_SITE / "cms" / "seed.mjs").decode("utf-8-sig").strip()
    data = json.loads(raw.removeprefix("export default").removesuffix(";"))
    if not (isinstance(data, dict) and isinstance(data.get("programs"), list)
            and data["programs"] and all(isinstance(p, dict) for p in data["programs"])
            and isinstance(data.get("times"), list) and data["times"]):
        raise ValueError("Invalid prospectus content")
    return data


def available() -> bool:
    try:
        content()
        for name in _REVIEWED:
            _reviewed(name)
        return all((_PUBLIC / name).is_file() for name in _ASSETS) and all(
            (_LOCAL / name).is_file() for name in (*_EXTRAS, "request.html"))
    except (OSError, ValueError, RuntimeError):
        return False


def _adapt(name: str, text: str) -> str:
    if name.endswith((".html", ".js")):
        text = text.replace("内部样稿", "本机试用").replace("内部预览", "本机试用")
    if name == "admissions.js":
        # The reviewed guide references the exam year, not the start of term.
        return text.replace("hb.year.startsWith('2027')", "hb.year.endsWith('2027')")
    if name == "programs.js":
        return text.replace(
            "if (new URLSearchParams(location.search).get('preview') === '1') search.set('preview','1');",
            "familyTags(search);")
    if name == "questions.js":
        # The original offline checklist starts with two sample questions.
        # Only forward questions the family actually checked.
        text = text.replace("new Set([0,1])", "new Set()")
        text = text.replace("$('#reset').onclick=", """$('#request-form').addEventListener('new-inquiry',()=>{
          marks.forEach(set=>set.clear());
          build();
        });
        $('#reset').onclick=""")
        return text.replace("咨询样稿（未提交）", "咨询单副本").replace(
            "已复制到剪贴板，未向任何人发送。", "已复制到剪贴板。")
    if not name.endswith(".html"):
        return text
    text = text.replace('<meta charset="utf-8">',
                        '<meta charset="utf-8"><script src="./family-nav.js"></script>')
    text = re.sub(r'<a\b[^>]*class="cms-link"[^>]*>[^<]*</a>', '', text)
    # Keep reference titles readable, without navigating outside this trial.
    text = re.sub(r'href="https?://[^"]+"', 'aria-disabled="true" title="本机试用不打开外部链接"', text)
    text = text.replace("高德地图查找", "试用期间不打开地图").replace("<h2>官方资料</h2>", "<h2>官方资料（试用期间不打开外链）</h2>")
    text = text.replace("预览及隐私说明", "试用及隐私说明")
    text = text.replace("查看答复示例并整理咨询单。", "查看答复示例，也可以提交咨询。试用时请只填虚构资料。")
    text = text.replace("查看招生咨询", "填写咨询单")
    text = text.replace("咨询单仅在浏览器中整理，不会提交。", "仅供本机试用，请填写虚构资料。提交后，咨询单会进入本机课序招生接待。")
    text = text.replace("招生咨询页仅在本机整理问题。", "提交的虚构咨询会进入本机课序招生接待。")
    text = text.replace("打开地图和官方资料时会前往第三方服务。托管方可能保留必要的访问日志。", "试用期间不打开站外链接。")
    text = text.replace("打开招考部门网页或高德地图时，您将前往第三方服务。网站托管服务可能保留必要的访问日志。", "试用期间不打开站外链接。")
    if name == "consult.html":
        form = _read(_LOCAL / "request.html").decode("utf-8")
        text = text.replace("</head>", '<link rel="stylesheet" href="./family-request.css">'
                            '<script defer src="./family-request.js"></script></head>')
        text = text.replace("<aside>", "<aside>" + form)
        text = text.replace("把想再确认的细节整理成一张咨询单。", "勾选想问的问题，提交给招生老师。")
        text = text.replace("问题只保留在当前页面，不会提交或预约。",
                            '请仅填写虚构资料。<a href="#request">填写咨询单</a>')
        text = text.replace("不收集姓名、电话、成绩或证件。清单仅供自己保存，未预约、未报名。",
                            '复制和打印仅包含班型及问题。<a href="#request">返回提交区</a>')
        text = text.replace('<h3 class="topichead">', '<h3 class="topichead" id="topics">')
        text = text.replace("勾选需要进一步了解的事项，生成咨询单。", "最多勾选 10 个问题，也可以直接提交咨询。")
    return text


def _handler(name: str):
    def serve():
        try:
            if name == "load-content.js":
                import outreach_config
                year = outreach_config.admission_year()
                prospectus = content()
                prospectus['year'] = f'{year - 1}–{year}'
                body = "window.HB = " + json.dumps(prospectus, allow_nan=False) + ";"
            elif name in _EXTRAS:
                body = _read(_LOCAL / name)
            elif name in _ASSETS:
                body = _read(_PUBLIC / name)
            else:
                body = _adapt(name, _reviewed(name))
        except (OSError, ValueError, RuntimeError):
            raise HTTPException(503, "本机简章暂时不可用，请检查官网文件版本。") from None
        return Response(body, media_type=_MEDIA[Path(name).suffix],
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    return serve


# Exact paths only. No directory mount, user-supplied filenames or CMS endpoints.
router.add_api_route("/", _handler("index.html"), methods=["GET"])
for _name in (*_REVIEWED, *_ASSETS, *_EXTRAS, "load-content.js"):
    router.add_api_route("/" + _name, _handler(_name), methods=["GET"])
