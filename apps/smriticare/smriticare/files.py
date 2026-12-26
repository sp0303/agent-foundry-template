"""Uploaded files. The first bytes alone decide the type; the browser's name and type
are ignored. Nothing is left behind when an upload is refused."""
import logging
import os
import re
import secrets
import shutil

from flask import current_app

MAX_BYTES = 10 * 1024 * 1024
TYPES = {
    "application/pdf": ("pdf", b"%PDF-"),
    "image/jpeg": ("jpg", b"\xff\xd8\xff"),
    "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
}
log = logging.getLogger("smriticare")


class UploadError(Exception):
    def __init__(self, key: str, status: int = 400):
        super().__init__(key)
        self.key = key
        self.status = status


def sniff(head: bytes) -> str | None:
    return next((mime for mime, (_, magic) in TYPES.items() if head.startswith(magic)), None)


def path_for(data_dir: str, family_id: int, stored_name: str) -> str:
    return os.path.join(data_dir, "uploads", str(int(family_id)), stored_name)


def remove(data_dir: str, family_id: int, stored_name: str) -> None:
    try:
        os.unlink(path_for(data_dir, family_id, stored_name))
    except FileNotFoundError:
        pass
    except OSError as error:
        log.warning("could not remove an upload for family %s: %s", family_id, type(error).__name__)


def check(upload) -> None:
    """Refuse a wrong, empty or too large file without keeping any of it."""
    stream = upload.stream
    head = stream.read(8)
    size = stream.seek(0, os.SEEK_END)
    stream.seek(0)
    if not size:
        raise UploadError("report.error.empty")
    if size > MAX_BYTES:
        raise UploadError("report.error.too_big")
    if sniff(head) is None:
        raise UploadError("report.error.type")


def save(upload, family_id: int) -> tuple[str, str, int]:
    """Store an uploaded file. Returns (stored_name, mime, size) or raises UploadError."""
    if upload is None or not upload.filename:
        raise UploadError("report.error.no_file")
    data_dir = current_app.config["DATA_DIR"]
    temp = os.path.join(data_dir, "tmp", secrets.token_hex(16))
    try:
        size, head = 0, b""
        with open(temp, "xb") as out:
            while chunk := upload.stream.read(64 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UploadError("report.error.too_big")
                if len(head) < 8:
                    head += chunk[:8 - len(head)]
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if not size:
            raise UploadError("report.error.empty")
        mime = sniff(head)
        if mime is None:
            raise UploadError("report.error.type")
        if shutil.disk_usage(data_dir).free - size < current_app.config["MIN_FREE_MB"] * 1024 * 1024:
            raise UploadError("report.error.disk", 507)
        stored = f"{secrets.token_hex(16)}.{TYPES[mime][0]}"
        target = path_for(data_dir, family_id, stored)
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        os.replace(temp, target)
        return stored, mime, size
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def clean_name(title: str, limit: int = 60) -> str:
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f\x7f-\x9f]', "-", title).strip(" .")
    return name[:limit] or "report"


def file_name(title: str, stored_name: str) -> str:
    return f"{clean_name(title)}.{stored_name.rsplit('.', 1)[-1]}"
