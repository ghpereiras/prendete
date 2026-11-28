import base64
import binascii
import io

from PIL import Image, UnidentifiedImageError

AVATAR_SIZE = 256
JPEG_QUALITY = 85
# Matches the client-side cap on the raw file the user picks, before cropping.
MAX_DECODED_BYTES = 8 * 1024 * 1024
# The only formats a decoder is ever run for. The cropper sends JPEG; PNG and WebP cover other clients. The sign-up
# route is public, and Pillow's less common decoders (TIFF, FPX, EPS, PDF, MIC...) are where its memory-safety bugs
# have been, so anything else is refused before it gets near one.
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")
# A small file can decode to an enormous image. 25 megapixels is about 75 MB as RGB, and the whole instance has 512 MB.
MAX_PIXELS = 25_000_000


class InvalidAvatarError(ValueError):
    pass


def process_avatar(data: str) -> bytes:
    """Decode, validate and normalize an avatar image to a square JPEG.

    Accepts a bare base64 string or a data URL (data:image/...;base64,...).
    Never trusts the client's crop or size: always re-crops to a centered
    square, resizes to AVATAR_SIZE and re-encodes as JPEG, so every stored
    avatar has the same predictable format and a small, bounded size.
    """
    encoded = data.split(",", 1)[1] if data.startswith("data:") else data

    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidAvatarError("Invalid base64 image data") from exc

    if len(raw) > MAX_DECODED_BYTES:
        raise InvalidAvatarError("Image is too large")

    try:
        probe = Image.open(io.BytesIO(raw), formats=ALLOWED_FORMATS)
        if probe.width * probe.height > MAX_PIXELS:  # known from the header, before anything is decoded
            raise InvalidAvatarError("Image is too large")
        probe.verify()
        image = Image.open(io.BytesIO(raw), formats=ALLOWED_FORMATS)  # verify() consumes the file; reopen to use it
    except InvalidAvatarError:  # our own "too large", which is a ValueError and must not be reworded below
        raise
    except Image.DecompressionBombError as exc:
        raise InvalidAvatarError("Image is too large") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidAvatarError("File is not a valid image") from exc

    image = image.convert("RGB")

    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    image = image.crop((left, top, left + side, top + side))
    image = image.resize((AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
