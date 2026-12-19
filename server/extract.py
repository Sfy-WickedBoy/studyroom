"""Bounded local document extraction. Original bytes always remain downloadable."""

import contextlib
import io
import math
import os
import posixpath
import re
import threading
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import NamedTuple

from defusedxml import ElementTree
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from .legacy import legacy_text

register_heif_opener()

MIB = 1024 * 1024
MAX_FILE = 50 * MIB
MAX_BODY = 120_000
MAX_PDF_PAGES = 200
MAX_OCR_PAGES = 8
IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "heif", "heic", "avif"}
PLAIN_EXT = set(
    [
        "txt",
        "text",
        "md",
        "mdx",
        "markdown",
        "tex",
        "log",
        "csv",
        "tsv",
        "json",
        "ipynb",
        "py",
        "java",
        "c",
        "cpp",
        "h",
        "hpp",
        "cs",
        "js",
        "ts",
        "sql",
        "r",
        "rs",
        "go",
        "kt",
        "m",
        "swift",
        "yaml",
        "yml",
        "srt",
        "vtt",
        "ass",
        "vue",
        "jsx",
        "tsx",
        "xml",
        "css",
    ]
)
OFFICE_EXT = {"docx", "pptx", "xlsx", "docm", "pptm", "xlsm", "odt", "odp", "ods", "epub"}

_pdf_lock = threading.Lock()  # PDFium must not be called concurrently.
_ocr_lock = threading.Lock()


class Location(NamedTuple):
    start: int
    end: int
    label: str
    page: int | None


@dataclass(frozen=True)
class Extraction:
    body: str
    status: str
    note: str
    locations: tuple[Location, ...] = ()


class ReadError(ValueError):
    pass


def filename(raw: str) -> str:
    name = PurePosixPath(raw.replace("\\", "/")).name
    clean = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069<>:"|?*]', "", name).strip(" .")
    if not clean:
        return "未命名文件"
    return clean if len(clean) < 181 else clean[:145] + "…" + clean[-32:]


def extension(name: str) -> str:
    return PurePosixPath(name).suffix[1:].lower()[:12] or "file"


def _decode(data: bytes):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for coding in ["utf-8-sig", "gb18030", "big5"]:
        try:
            return data.decode(coding)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b-\x1f]+", " ", text).strip()
    return re.sub(r"\n{3,}", "\n\n", text)


def _located_text(blocks, separator: str):
    """Normalize each block before counting code points. Separators have no source."""
    parts, spans = [], []
    size = 0
    for text, label, page in blocks:
        text = _clean(text)
        if not text:
            continue
        start = size + (len(separator) if parts else 0)
        size = start + len(text)
        parts.append(text)
        if label and start < MAX_BODY:
            spans.append(Location(start, min(size, MAX_BODY), label, page))
        if size >= MAX_BODY:
            break
    return separator.join(parts), tuple(spans)


@lru_cache(maxsize=1)
def _ocr_engine(hosted: bool):
    import onnxruntime
    from rapidocr_onnxruntime import RapidOCR

    onnxruntime.disable_telemetry_events()
    # Default detection enlarges short strips, defeating the pixel budget.
    options = dict(det_limit_type="max", min_side_len=1, rec_batch_num=1, cls_batch_num=2)
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, **(options if hosted else {}))


def _read_page(image: Image.Image, engine, pixel_limit: int):
    """Recognize wide, overlapping bands. Own each line by its vertical center."""
    padding = 56
    max_height = pixel_limit // image.width
    bands = (
        1 if image.height <= max_height else math.ceil(image.height / (max_height - 2 * padding))
    )
    for i in range(bands):
        start = i * image.height // bands
        end = (i + 1) * image.height // bands
        top = max(0, start - padding)
        region = (0, top, image.width, min(image.height, end + padding))
        lines, _ = engine(image if bands == 1 else image.crop(region))
        for box, text, score in lines or ():
            center = top + sum(y for _, y in box) / len(box)
            if score >= 0.45 and start <= center < end:
                yield text


def _ocr(image: Image.Image) -> str:
    if image.width * image.height > 32_000_000:
        raise ReadError("图片分辨率过高，请压缩后再上传")
    hosted = os.getenv("STUDYROOM_HOSTED") == "1"
    side = 1650 if hosted else 1900
    # Let JPEG decoders reduce the resolution before allocating a full-sized copy.
    image.thumbnail((side, side))
    image = ImageOps.exif_transpose(image).convert("RGB")
    with _ocr_lock:
        return "\n".join(_read_page(image, _ocr_engine(hosted), 600_000 if hosted else side**2))


def _ocr_pdf_page(page):
    longest = max(page.get_size())
    if longest <= 0:
        return ""
    bitmap = page.render(scale=min(3, 1650 / longest))
    try:
        return _clean(_ocr(bitmap.to_pil()))
    finally:
        bitmap.close()


def _pdf(data: bytes):
    import pypdfium2 as pdfium

    parts = []
    scanned = 0
    skipped = 0
    failed = 0
    used = 0
    size = 0
    with _pdf_lock:
        doc = pdfium.PdfDocument(data)
        try:
            page_count = len(doc)
            for index in range(min(page_count, MAX_PDF_PAGES)):
                page = doc[index]
                try:
                    textpage = page.get_textpage()
                    try:
                        content = _clean(textpage.get_text_bounded())
                    finally:
                        textpage.close()
                    if len(content) < 12:
                        if scanned >= MAX_OCR_PAGES:
                            skipped += 1
                        else:
                            scanned += 1
                            try:
                                recognized = _ocr_pdf_page(page)
                            except (ImportError, RuntimeError, OSError, ValueError):
                                # Keep the text layer and the surrounding pages on OCR failure.
                                failed += 1
                            else:
                                if len(recognized) > len(content):
                                    content = recognized
                                    used += 1
                    parts.append((content, f"第 {index + 1} 页", index + 1))
                    size += len(content)
                finally:
                    page.close()
                if size >= MAX_BODY:
                    break
        finally:
            doc.close()
    note = f"PDF 共 {page_count} 页，已分析前 {len(parts)} 页"
    if used:
        note += f"，其中 {used} 页使用 OCR"
    if failed:
        note += f"，{failed} 页 OCR 失败"
    if skipped:
        note += f"，已跳过 {skipped} 页低文字量页面"
    body, spans = _located_text(parts, "\n\n")
    return body, note, spans


class HtmlText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "noscript"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script", "noscript"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def _html(data: bytes):
    parser = HtmlText()
    parser.feed(_decode(data))
    return "\n".join(parser.parts)


def _natural_sort(path: str):
    return re.sub(r"\d+", lambda x: x[0].zfill(10), path)


def _bounded_zip(archive: zipfile.ZipFile, *, batch=False):
    members = [m for m in archive.infolist() if not m.is_dir()]
    limit = 30 if batch else 4096
    if len(members) > limit or sum(m.file_size for m in members) > 100 * MIB:
        raise ReadError(f"压缩包最多 {limit} 个条目，解压后总大小不能超过 100 MB")
    if any(m.flag_bits & 1 for m in members):
        raise ReadError("无法读取加密文件，请解密后再上传")
    return members


def unpack(data: bytes) -> list[tuple[str, bytes]]:
    """Read a single archive level in memory. Paths are never written to disk."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = []
            for item in _bounded_zip(archive, batch=True):
                if item.file_size > MAX_FILE:
                    raise ReadError("压缩包中的单个文件不能超过 50 MB")
                if not item.file_size or item.filename.startswith("__MACOSX/"):
                    continue
                name = item.filename
                if not item.flag_bits & 0x800:
                    with contextlib.suppress(UnicodeError):
                        name = name.encode("cp437").decode("gb18030")
                if PurePosixPath(name).name.startswith("."):
                    continue
                entries.append((filename(name), archive.read(item)))
            if not entries:
                raise ReadError("压缩包里没有可导入的文件")
            return entries
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as exc:
        raise ReadError("无法打开 ZIP 压缩包，请检查文件或解压后单独上传") from exc


def _tag(node):
    return node.tag.split("}")[-1]


def _presentation_sources(archive, names) -> dict[str, int]:
    """Map parts to their actual slide order, never to the number in slideN.xml."""
    if "ppt/presentation.xml" not in names:
        return {}
    members = set(names)
    if len(members) != len(names):
        return {}

    def metadata(path):
        if path in members and archive.getinfo(path).file_size <= 2 * MIB:
            with contextlib.suppress(ElementTree.ParseError, ValueError):
                return ElementTree.fromstring(archive.read(path))
        return ()

    def relationships(part):
        folder, name = posixpath.split(part)
        targets = {}
        for relation in metadata(f"{folder}/_rels/{name}.rels"):
            if _tag(relation) != "Relationship":
                continue
            key = relation.get("Id")
            target = relation.get("Target", "")
            if not key or not target or relation.get("TargetMode", "Internal") != "Internal":
                continue
            path = posixpath.normpath(posixpath.join(folder, target)).removeprefix("/")
            if path in members:
                if key in targets:
                    return {}  # Ambiguous relationship table.
                targets[key] = path
        return targets

    slides = next((n for n in metadata("ppt/presentation.xml") if _tag(n) == "sldIdLst"), ())
    targets = relationships("ppt/presentation.xml")
    sources = {}

    def link(path, number):
        # An image shared by several slides has no unique source.
        sources[path] = number if sources.get(path, number) == number else 0

    for number, slide in enumerate((s for s in slides if _tag(s) == "sldId"), 1):
        rid = next((v for k, v in slide.attrib.items() if k.endswith("}id")), "")
        part = targets.get(rid, "")
        if re.fullmatch(r"ppt/slides/[^/]+\.xml", part):
            link(part, number)
    for part, number in list(sources.items()):
        for path in relationships(part).values():
            if path.startswith(("ppt/notesSlides/", "ppt/media/")):
                link(path, number)
    return {name: n for name, n in sources.items() if n}


def _office(data: bytes):
    chunks = []
    size = 0
    shared = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = sorted([m.filename for m in _bounded_zip(archive)], key=_natural_sort)
        sources = _presentation_sources(archive, names)

        def order(name):
            # Keep a slide, its embedded image text and its notes together.
            return name not in sources, sources.get(name, 0), name.startswith("ppt/notesSlides/")

        if sources:
            names.sort(key=order)
        if "xl/sharedStrings.xml" in names:
            if archive.getinfo("xl/sharedStrings.xml").file_size > 24 * MIB:
                raise ReadError("共享文本过大，建议拆分表格")
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(x.itertext()) for x in root if _tag(x) == "si"]
        sparse_slides = set()
        for name in names:
            if not re.fullmatch(
                r"word/(document|header\d+|footer\d+|footnotes|endnotes)\.xml"
                r"|ppt/(slides|notesSlides)/[^/]+\.xml"
                r"|xl/worksheets/sheet\d+\.xml|content\.xml|.*\.x?html?",
                name,
                re.I,
            ):
                continue
            if archive.getinfo(name).file_size > 24 * MIB:
                raise ReadError("文档中的单个分区过大，建议拆分文件")
            xml = archive.read(name)
            if name.endswith(("html", "htm")):
                text = _html(xml)
                chunks.append((name, text))
                size += len(text)
                if size >= MAX_BODY:
                    break
                continue
            root = ElementTree.fromstring(xml)
            lines = []
            for element in root.iter():
                tag = _tag(element)
                if tag == "row" and name.startswith("xl/"):
                    values = []
                    for cell in element:
                        value = "".join(cell.itertext())
                        if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                            value = shared[int(value)]
                        values.append(value)
                    line = "  ".join(values)
                elif tag in {"p", "h"}:
                    if name == "content.xml":
                        line = "".join(element.itertext())
                    else:
                        line = "".join(el.text or "" for el in element.iter() if _tag(el) == "t")
                else:
                    continue
                if line.strip():
                    lines.append(line.strip())
                    size += len(line)
                if size >= MAX_BODY:
                    break
            text = "\n".join(lines)
            if name.startswith("ppt/slides/") and name in sources and len(text) < 12:
                sparse_slides.add(sources[name])
            chunks.append((name, text))
            if size >= MAX_BODY:
                break
        images = 0
        if size < 80 or (size < MAX_BODY and sparse_slides):
            for media in names:
                if not media.startswith(("word/media/", "ppt/media/", "xl/media/", "Pictures/")):
                    continue
                if size >= 80 and sources.get(media) not in sparse_slides:
                    continue
                if extension(media) not in IMAGE_EXT:
                    continue
                if archive.getinfo(media).file_size > 12 * MIB:
                    continue
                with (
                    contextlib.suppress(
                        ImportError, RuntimeError, OSError, ValueError, Image.DecompressionBombError
                    ),
                    Image.open(io.BytesIO(archive.read(media))) as image,
                ):
                    if image.width * image.height >= 100_000:
                        images += 1
                        content = _ocr(image)
                        if content:
                            chunks.append((media, content))
                if images >= MAX_OCR_PAGES:
                    break
    if sources:
        chunks.sort(key=lambda item: order(item[0]))
    blocks = []
    for name, text in chunks:
        label = ""
        if name in sources:
            label = f"第 {sources[name]} 张幻灯片"
            if name.startswith("ppt/notesSlides/"):
                label += " · 备注"
            elif name.startswith("ppt/media/"):
                label += " · 图片"
        blocks.append((text, label, None))
    body, spans = _located_text(blocks, "\n")
    return body, images, spans


def _xls(data: bytes) -> str:
    import xlrd

    book = xlrd.open_workbook(file_contents=data, on_demand=True)
    parts = []
    size = 0
    try:
        for idx in range(book.nsheets):
            sheet = book.sheet_by_index(idx)
            parts.append(sheet.name)
            for i in range(sheet.nrows):
                line = "  ".join(str(v) for v in sheet.row_values(i))
                parts.append(line)
                size += len(line)
                if size >= MAX_BODY:
                    return "\n".join(parts)
            book.unload_sheet(idx)
    finally:
        book.release_resources()
    return "\n".join(parts)


def extract(name: str, data: bytes) -> Extraction:
    ext = extension(name)
    note = "已提取正文"
    status = "text"
    spans = ()
    try:
        if ext in PLAIN_EXT:
            text = _decode(data[: MAX_BODY * 4])
        elif ext in IMAGE_EXT:
            with Image.open(io.BytesIO(data)) as image:
                text = _ocr(image)
            note, status = "OCR 文字识别，建议核对公式与手写内容", "ocr"
        elif ext == "pdf":
            text, note, spans = _pdf(data)
            if "使用 OCR" in note:
                status = "ocr"
        elif ext in OFFICE_EXT or (
            ext in {"doc", "ppt", "xls", "wps", "dps", "et"} and data.startswith(b"PK")
        ):
            text, images, spans = _office(data)
            if images:
                note, status = f"已提取正文，并对 {images} 张内嵌图片使用 OCR", "ocr"
        elif ext == "rtf" or (ext in {"doc", "wps"} and data.startswith(b"{\\rtf")):
            from striprtf.striprtf import rtf_to_text

            text = rtf_to_text(data[: 4 * MIB].decode("latin1"), errors="ignore")
        elif ext in ("html", "htm") or (
            ext in {"doc", "xls", "wps"} and data.lstrip().startswith(b"<")
        ):
            text = _html(data[: 4 * MIB])
        elif ext in ("doc", "ppt", "wps", "dps"):
            text = legacy_text(data, MAX_BODY)
            note = "已尝试读取旧版文档的文本，复杂排版或嵌入对象可能缺失"
        elif ext in ("xls", "et"):
            text = _xls(data)
        else:
            return Extraction("", "filename", "此格式仅按文件名归类，已保留原件")
    except ReadError as exc:
        return Extraction("", "filename", f"{exc}，暂按文件名归类")
    except Exception:
        # Third-party parsers raise format-specific errors. Keep the original accessible.
        return Extraction(
            "", "filename", "正文读取失败，可能已加密、损坏或格式不兼容，暂按文件名归类"
        )
    if not spans:
        text = _clean(text)
    if not text:
        return Extraction("", "filename", "没有识别到文字，暂按文件名归类")
    if len(text) > MAX_BODY:
        note += f"，仅保留前 {MAX_BODY:,} 字供分析"
    return Extraction(text[:MAX_BODY], status, note, spans)
