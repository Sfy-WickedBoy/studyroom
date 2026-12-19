"""Serve the original file in bounded chunks, including PDF.js single-range reads."""

import re
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from .db import connect

_LOCATE = """SELECT o.rowid AS rid, m.name, length(o.content) AS size
             FROM workspace_materials m JOIN originals o ON o.material_id=m.id
             WHERE m.id=? AND m.user_id=?"""
_CHUNK = 512 * 1024


def _bounds(header: str, size: int) -> tuple[int, int]:
    # Half-open internally. Uploaded files cannot exceed 50 MiB.
    match = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", header.strip(), re.I)
    if match:
        left, right = match.groups()
        if left:
            start = int(left)
            stop = min(size, int(right) + 1) if right else size
            if start < stop:
                return start, stop
        elif right and int(right) > 0:
            return max(0, size - int(right)), size
    raise HTTPException(416, "文件范围无效", headers={"Content-Range": f"bytes */{size}"})


def original_response(path, user_id: str, file_id: str, byte_range: str | None):
    with connect(path) as db:
        item = db.execute(_LOCATE, (file_id, user_id)).fetchone()
    if not item:
        raise HTTPException(404, "找不到这份资料")

    size = item["size"]
    start, stop = _bounds(byte_range, size) if byte_range else (0, size)
    headers = {
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(item["name"], safe=""),
        "Accept-Ranges": "bytes",
        "Content-Length": str(stop - start),
    }
    if byte_range:
        headers["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"

    def chunks():
        # The consumer may stall or switch threads. Close each read transaction
        # before yielding, and never reuse a rowid after a delete or VACUUM.
        for offset in range(start, stop, _CHUNK):
            with connect(path) as db:
                row = db.execute(_LOCATE, (file_id, user_id)).fetchone()
                if not row:
                    return
                with db.blobopen("originals", "content", row["rid"], readonly=True) as blob:
                    blob.seek(offset)
                    data = blob.read(min(_CHUNK, stop - offset))
            yield data

    return StreamingResponse(
        chunks(),
        status_code=206 if byte_range else 200,
        headers=headers,
        media_type="application/octet-stream",
    )
