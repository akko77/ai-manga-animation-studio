"""Read ordered, unencrypted full-page image records from scanned MOBI books."""
import io
import struct
from PIL import Image


def image_records(path):
    result = []
    with path.open("rb") as f:
        size = f.seek(0, 2)
        f.seek(0)
        header = f.read(78)
        if header[60:68] != b"BOOKMOBI":
            raise ValueError("Not a MOBI image book")
        count = int.from_bytes(header[76:78], "big")
        starts = [struct.unpack(">II", f.read(8))[0] for _ in range(count)] + [size]
        if count < 2 or starts[0] < 78 + count * 8 or any(
                a >= b for a, b in zip(starts, starts[1:])):
            raise ValueError("Invalid record offsets")
        f.seek(starts[0])
        info = f.read(112)
        if info[12:14] != b"\0\0" or info[16:20] != b"MOBI":
            raise ValueError("Only unencrypted image books are supported")
        first = int.from_bytes(info[108:112], "big")
        for a, b in zip(starts[first:count], starts[first+1:]):
            f.seek(a)
            if f.read(2) not in (b"\xff\xd8", b"\x89P") or b - a > 64*1024**2:
                continue
            f.seek(a)
            with Image.open(io.BytesIO(f.read(b-a))) as im:
                if min(im.size) >= 300 and max(im.size) >= 550 and im.width*im.height <= 65_000_000:
                    result.append((a,b-a))
    if not result:
        raise ValueError("No full-page records")
    return result


def read_image(path, region):
    offset, length = region
    with path.open("rb") as f:
        f.seek(offset)
        with Image.open(io.BytesIO(f.read(length))) as im:
            return im.convert("RGB")
