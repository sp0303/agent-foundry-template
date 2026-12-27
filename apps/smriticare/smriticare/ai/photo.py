"""Make the copy of a photo that is sent: upright, small, a fresh JPEG with nothing about
where or when it was taken. The stored original is not touched."""
import io

from PIL import Image, ImageOps

MAX_PIXELS = 50_000_000
LONG_EDGE = 2000


class BadPhoto(Exception):
    """The photo cannot be opened, or is too large to open safely."""


def prepare(path: str) -> bytes:
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise BadPhoto()
            scale = min(1, LONG_EDGE / max(width, height))
            image.draft("RGB", (round(width * scale), round(height * scale)))  # smaller JPEG decoding
            upright = ImageOps.exif_transpose(image)
            if upright.has_transparency_data:
                see_through = upright.convert("RGBA")
                flat = Image.new("RGB", upright.size, "white")
                flat.paste(see_through, mask=see_through.getchannel("A"))
            else:
                flat = upright.convert("RGB")
            flat.thumbnail((LONG_EDGE, LONG_EDGE))
            flat.info.clear()  # EXIF, location and comments would otherwise be written again
            out = io.BytesIO()
            flat.save(out, "JPEG", quality=85)
            return out.getvalue()
    except BadPhoto:
        raise
    except Exception:  # Pillow raises many kinds for a damaged file
        raise BadPhoto() from None
