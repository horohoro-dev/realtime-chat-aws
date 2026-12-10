import io

import pytest
from PIL import Image

import pages
import webp

RED = (255, 0, 0)
BLUE = (0, 0, 255)


def make_pdf(pages_spec: list[tuple[int, int, str]]) -> bytes:
    """ページごとに（幅、高さ、塗りの色の PDF の演算子）を受け、全面を塗った PDF を作る。

    塗りの色の例：赤は "1 0 0 rg"。
    """
    page_count = len(pages_spec)
    # 1：カタログ、2：ページの一覧、3 から：ページと内容のストリームを交互に置く
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{3 + index * 2} 0 R".encode() for index in range(page_count))
        + f"] /Count {page_count} >>".encode(),
    ]
    for index, (width, height, color) in enumerate(pages_spec):
        content = f"{color} 0 0 {width} {height} re f".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
            f"/Contents {4 + index * 2} 0 R >>".encode()
        )
        objects.append(
            f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
        )

    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(output)


def assert_close(actual: tuple[int, ...], expected: tuple[int, ...], tolerance: int = 40) -> None:
    assert all(abs(a - e) <= tolerance for a, e in zip(actual, expected, strict=True)), actual


def thumbnail_of(data: bytes) -> Image.Image:
    thumbnail = Image.open(io.BytesIO(webp.to_thumbnail_webp(pages.render_first_page(data))))
    assert thumbnail.format == "WEBP"
    return thumbnail


def test_first_page_becomes_thumbnail():
    data = make_pdf([(595, 842, "1 0 0 rg"), (595, 842, "0 0 1 rg")])

    thumbnail = thumbnail_of(data)

    assert thumbnail.size == (283, 400)
    assert_close(thumbnail.convert("RGB").getpixel((141, 200)), RED)
    assert len(thumbnail.getexif()) == 0
    assert "exif" not in thumbnail.info
    assert "xmp" not in thumbnail.info


def test_landscape_page_is_limited_by_its_width():
    thumbnail = thumbnail_of(make_pdf([(842, 595, "0 0 1 rg")]))

    assert thumbnail.size == (400, 283)
    assert_close(thumbnail.convert("RGB").getpixel((200, 141)), BLUE)


def test_small_page_is_rendered_to_thumbnail_size():
    thumbnail = thumbnail_of(make_pdf([(100, 50, "1 0 0 rg")]))

    assert thumbnail.size == (400, 200)


def png_bytes() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (64, 64), RED).save(output, format="PNG")
    return output.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(png_bytes(), id="png"),
        pytest.param(b"\x00\x00\x00\x18ftypmp42" + bytes(64), id="mp4"),
        pytest.param(b"not a pdf", id="text"),
        pytest.param(b"", id="empty"),
        pytest.param(b"%PDF-1.4\n%%EOF\n", id="header-only"),
    ],
)
def test_file_that_is_not_a_pdf_is_rejected(data):
    with pytest.raises(pages.UnreadableFileError):
        pages.render_first_page(data)


def test_pdf_without_pages_is_rejected():
    with pytest.raises(pages.UnreadableFileError):
        pages.render_first_page(make_pdf([]))
