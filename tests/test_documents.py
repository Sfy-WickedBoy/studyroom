import io
import struct
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from server.classify import Document, decide
from server.extract import MAX_BODY, ReadError, _read_page, extract, filename, unpack
from server.legacy import _powerpoint_records, _word_pieces

EXAMPLES = Path(__file__).resolve().parents[1] / "server/examples"


@pytest.mark.parametrize("path", list(EXAMPLES.glob("*")), ids=lambda p: p.name)
def test_real_examples(path):
    result = extract(path.name, path.read_bytes())
    assert result.status == "text"
    assert len(result.body) > 120
    assert "STUDYROOM" in result.body or "单词" in result.body


def test_encoding_html_and_size():
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        text = "高等数学\r\n第二章 极限与连续"
        assert extract("test.txt", text.encode(encoding)).body == text.replace("\r\n", "\n")
    html = "<h2>标题</h2><script>alert('not notes')</script><p>重点</p>"
    assert extract("old.doc", html.encode()).body == "标题\n重点"
    long = extract("test.md", ("线代" * 100000).encode())
    assert len(long.body) == MAX_BODY and "保留" in long.note
    assert filename("..\\a/b/课件.pptx") == "课件.pptx"


def test_archive_limits_and_lazy_extraction():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in range(31):
            z.writestr(str(i), "word")
    with pytest.raises(ReadError):
        unpack(buf.getvalue())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<doc><p><t>积分</t><t>方程</t></p></doc>")
    assert extract("笔记.docx", buf.getvalue()).body == "积分方程"


def test_legacy_word_and_powerpoint_text_streams():
    # A minimal Unicode Word piece and nested PPT text records.
    doc = bytearray(1024)
    text = "计算机网络：三次握手"
    raw = text.encode("utf-16-le")
    doc[650 : 650 + len(raw)] = raw
    struct.pack_into("<I", doc, 76, len(text))
    pieces = struct.pack("<IIHIH", 0, len(text), 0, 650, 0)
    table = struct.pack("<BI", 2, len(pieces)) + pieces
    struct.pack_into("<II", doc, 0x1A2, 0, len(table))
    assert _word_pieces(bytes(doc), table, 500) == text
    slide = struct.pack("<HHI", 0, 4000, len(raw)) + raw
    slide += struct.pack("<HHI", 0, 4008, 3) + b"TCP"
    records = struct.pack("<HHI", 15, 1006, len(slide)) + slide
    assert _powerpoint_records(records, 500) == text + "\nTCP"


@pytest.fixture(scope="module")
def lecture():
    image = Image.new("RGB", (1060, 330), "white")
    font = Path("C:/Windows/Fonts/msyh.ttc")
    if font.exists():
        face = ImageFont.truetype(str(font), 48)
        lines = ["第三章 线性表和链表", "二叉树的遍历与时间复杂度"]
        keyword = "二叉树"
    else:
        face = ImageFont.load_default(size=48)
        lines = ["Data Structures", "Binary tree traversal"]
        keyword = "binary"
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((60, 60 + 90 * i), line, font=face, fill="black")
    return image, keyword


@pytest.mark.parametrize("fmt", ["PNG", "HEIF", "PDF", "PPTX"])
def test_local_ocr_including_scan_and_image_slides(lecture, fmt):
    picture, keyword = lecture
    buf = io.BytesIO()
    picture.save(buf, format="PNG" if fmt == "PPTX" else fmt)
    if fmt == "PPTX":
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as deck:
            deck.writestr("ppt/slides/slide1.xml", "<slide><p/></slide>")
            deck.writestr("ppt/media/image1.png", buf.getvalue())
        buf = archive
    result = extract("lecture." + fmt, buf.getvalue())
    assert keyword in result.body.casefold(), result
    assert "OCR" in result.note


def test_server_ocr_bands_respect_memory_limit_and_do_not_repeat_lines():
    page = Image.new("I", (1170, 1650))
    for y in range(page.height):
        page.putpixel((0, y), y)
    centers = [12, 407, 412, 418, 825, 1240, 1640]

    def recognize(band):
        assert band.width * band.height <= 600_000
        offset = band.getpixel((0, 0))
        return [
            ([(0, y - offset - 5), (40, y - offset + 5)], str(y), 0.99)
            for y in centers
            if offset <= y < offset + band.height
        ], None

    assert list(_read_page(page, recognize, 600_000)) == list(map(str, centers))


def test_hosted_ocr_camera_page(monkeypatch):
    monkeypatch.setenv("STUDYROOM_HOSTED", "1")
    page = Image.new("RGB", (2200, 3100), "white")
    draw = ImageDraw.Draw(page)
    face = ImageFont.load_default(size=78)
    for y, label in [(120, "Linear algebra"), (1520, "Matrix"), (2860, "Vector")]:
        draw.text((130, y), label, fill="black", font=face)
    jpeg = io.BytesIO()
    page.save(jpeg, format="JPEG", quality=90)
    item = extract("photo.jpg", jpeg.getvalue())
    assert item.status == "ocr"
    assert all(word in item.body.casefold() for word in ["linear", "matrix", "vector"])


def courses(*names):
    return [{"id": n, "name": n, "plan_title": n, "sample": False} for n in names]


@pytest.mark.parametrize(
    ("name", "body", "expected"),
    [
        ("a.md", "矩阵的线性方程组与行列式求解", "线性代数"),
        ("a.txt", "导数与定积分", "高等数学"),
        ("课堂笔记.txt", "二叉树", "数据结构"),
        ("a.png", "正态分布的数学期望", "概率论与数理统计"),
        ("12.pptx", "计算机网络的传输层和数据链路层", "计算机网络"),
        ("四级冲刺.mp3", "", "大学英语"),
        ("memo.py", "def test(): return 1", "Python"),
        ("高数上-习题集.doc", "", "高等数学"),
        ("复习.txt", "高等数学和线性代数", None),
        ("学校通知.md", "请周三准时集合", None),
    ],
)
def test_course_matching(name, body, expected):
    subjects = courses(
        "高等数学", "数据结构", "线性代数", "概率论与数理统计", "计算机网络", "大学英语", "Python"
    )
    match = decide(Document(name, body), subjects)
    assert match.subject == expected, match


def test_same_course_across_plans_needs_evidence():
    first, second = courses("高等数学", "高等数学")
    first.update(id="finals", plan_title="期末考试")
    second.update(id="entrance", plan_title="考研冲刺")
    assert decide(Document("高数.txt", ""), [first, second]).subject is None
    assert decide(Document("考研冲刺-高数.md", ""), [first, second]).subject == "entrance"
