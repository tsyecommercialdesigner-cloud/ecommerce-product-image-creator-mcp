"""Read local images and validate bytes, formats and resource budgets."""

import hashlib
import io
import os
import stat
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, UnidentifiedImageError


class FileSafetyError(ValueError):
    """Input cannot be safely read or decoded."""


@dataclass(frozen=True)
class ResourceBudget:
    """Caller-supplied technical protections, not a business file size limit."""

    max_file_bytes: int
    max_pixels: int
    max_decoded_bytes: int

    def __post_init__(self) -> None:
        if min(self.max_file_bytes, self.max_pixels, self.max_decoded_bytes) <= 0:
            raise ValueError("Resource protections must be positive")


@dataclass(frozen=True)
class ImageInput:
    data: bytes = field(repr=False)
    sha256: str
    mime: str


@dataclass(frozen=True)
class ValidatedImage:
    sha256: str
    mime: str
    width: int
    height: int


def validate_image_bytes(
    data: bytes, declared_mime: str, budget: ResourceBudget
) -> ValidatedImage:
    """Validate actual image bytes with the same limits used for reference inputs."""
    if not data or len(data) > budget.max_file_bytes:
        raise FileSafetyError("Input exceeds technical resource protection")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                actual = {"PNG": "image/png", "JPEG": "image/jpeg"}.get(
                    image.format or ""
                )
                if actual is None or actual != declared_mime:
                    raise FileSafetyError("Image format does not match declaration")
                width, height = image.size
                pixels = width * height
                if (
                    width <= 0
                    or height <= 0
                    or pixels > budget.max_pixels
                    or pixels * max(4, len(image.getbands())) > budget.max_decoded_bytes
                ):
                    raise FileSafetyError("Image exceeds technical decode protection")
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
        return ValidatedImage(hashlib.sha256(data).hexdigest(), actual, width, height)
    except FileSafetyError:
        raise
    except (
        OSError,
        ValueError,
        MemoryError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
        UnidentifiedImageError,
    ):
        raise FileSafetyError("Input cannot be safely read or decoded") from None


def _windows_handle_path(fd: int) -> Path:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = kernel.GetFinalPathNameByHandleW
    fn.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    fn.restype = wintypes.DWORD
    handle = msvcrt.get_osfhandle(fd)
    required = fn(handle, None, 0, 0)
    if not required:
        raise FileSafetyError("Unable to verify opened file path")
    buffer = ctypes.create_unicode_buffer(required + 1)
    length = fn(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise FileSafetyError("Unable to verify opened file path")
    value = buffer.value
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(value)


def read_reference(
    path: Path, declared_mime: str, budget: ResourceBudget
) -> ImageInput:
    """Read one regular local file. Reject links and changes during the read."""
    if not path.is_absolute() or ".." in path.parts:
        raise FileSafetyError("Absolute input paths required")
    if path.drive.startswith("\\"):
        raise FileSafetyError("Network input paths are not accepted")
    try:
        for entry in (*reversed(path.parents), path):
            info = entry.lstat()
            if (
                stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise FileSafetyError("Links and reparse points are not accepted")
            if entry == path and not stat.S_ISREG(info.st_mode):
                raise FileSafetyError("Input is not a regular file")
        expected = path.resolve(strict=True)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise FileSafetyError("Input is not a regular file")
            if (
                sys.platform == "win32"
                and _windows_handle_path(source.fileno()).resolve() != expected
            ):
                raise FileSafetyError("Opened file path changed")
            data = source.read(budget.max_file_bytes + 1)
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                after.st_size,
                after.st_mtime_ns,
                after.st_ino,
            ):
                raise FileSafetyError("Input changed during reading")
            current_link = path.lstat()
            if (
                stat.S_ISLNK(current_link.st_mode)
                or getattr(current_link, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise FileSafetyError("Input path changed during reading")
            current = path.stat()
            if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
                current.st_dev,
                current.st_ino,
                current.st_size,
                current.st_mtime_ns,
            ):
                raise FileSafetyError("Input path changed during reading")
            if len(data) > budget.max_file_bytes:
                raise FileSafetyError("Input exceeds technical resource protection")
        verified = validate_image_bytes(data, declared_mime, budget)
        return ImageInput(data=data, sha256=verified.sha256, mime=verified.mime)
    except FileSafetyError:
        raise
    except (
        OSError,
        ValueError,
        MemoryError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
        UnidentifiedImageError,
    ):
        raise FileSafetyError("Input cannot be safely read or decoded") from None
