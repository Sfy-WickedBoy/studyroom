"""Read main text from unencrypted Office 97–2003 streams without invoking Office."""

import io
from struct import unpack_from

import olefile


def _word_pieces(doc: bytes, table: bytes, limit: int) -> str:
    # MS-DOC §2.4.1. Only the main story, excluding any revision remnants,
    # headers, comments and other subdocuments that may still exist in the stream.
    chars = min(limit, unpack_from("<I", doc, 76)[0])
    pos, length = unpack_from("<II", doc, 0x1A2)
    clx = table[pos : pos + length]
    index = 0
    while index < len(clx) and clx[index] == 1:
        index += 3 + unpack_from("<H", clx, index + 1)[0]
    if index >= len(clx) or clx[index] != 2:
        return ""
    size = unpack_from("<I", clx, index + 1)[0]
    pieces = clx[index + 5 : index + 5 + size]
    count = (size - 4) // 12
    if size != len(pieces) or not 0 < count <= limit or size != 12 * count + 4:
        return ""
    text = []
    for i in range(count):
        start, end = unpack_from("<II", pieces, 4 * i)
        if end < start:
            return ""
        if start >= chars:
            break
        n = min(end, chars) - start
        code = unpack_from("<I", pieces, 4 * (count + 1) + 8 * i + 2)[0]
        pos = code & 0x3FFFFFFF
        if code & 0x40000000:
            pos //= 2
            text.append(doc[pos : pos + n].decode("cp1252", "replace"))
        else:
            text.append(doc[pos : pos + 2 * n].decode("utf-16-le", "replace"))
    return "".join(text).replace("\r", "\n").replace("\x07", " ")


def _powerpoint_records(data: bytes, limit: int):
    # MS-PPT TextCharsAtom and TextBytesAtom records inside nested containers.
    cursor = 0
    parts = []
    used = 0
    while cursor + 8 <= len(data) and used < limit:
        flags, kind, size = unpack_from("<HHI", data, cursor)
        cursor += 8
        if cursor + size > len(data):
            break
        if flags & 15 == 15:
            continue
        if kind in {0x0FA0, 0x0FA8}:
            encoding = "utf-16-le" if kind == 0x0FA0 else "latin1"
            content = (
                data[cursor : cursor + min(size, limit * 2)].decode(encoding, "replace").strip()
            )
            if content:
                parts.append(content.replace("\r", "\n"))
                used += len(content)
        cursor += size
    return "\n".join(dict.fromkeys(parts))


def legacy_text(data: bytes, limit: int) -> str:
    with olefile.OleFileIO(io.BytesIO(data)) as doc:
        if doc.exists("PowerPoint Document"):
            return _powerpoint_records(doc.openstream("PowerPoint Document").read(), limit)
        if doc.exists("WordDocument"):
            word = doc.openstream("WordDocument").read()
            flags = unpack_from("<H", word, 10)[0]
            if flags & 0x0100:
                return ""
            table = "1Table" if flags & 0x0200 else "0Table"
            return _word_pieces(word, doc.openstream(table).read(), limit)
    return ""
