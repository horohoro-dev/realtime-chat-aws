import io

import pytest
from PIL import Image

import images

# EXIF のタグの番号
ORIENTATION = 0x0112
GPS_INFO = 0x8825
MAKE = 0x010F
# 表示するときに時計回りに90度回す
ORIENTATION_ROTATE_90_CW = 6

RED = (255, 0, 0)
BLUE = (0, 0, 255)


def encode(image: Image.Image, image_format: str, **params: object) -> bytes:
    output = io.BytesIO()
    image.save(output, format=image_format, **params)
    return output.getvalue()


def exif_with_location() -> Image.Exif:
    exif = Image.Exif()
    exif[MAKE] = "TestCamera"
    exif[GPS_INFO] = {1: "N", 2: (35.0, 41.0, 0.0), 3: "E", 4: (139.0, 41.0, 0.0)}
    return exif


def open_webp(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    assert image.format == "WEBP"
    return image


def assert_no_metadata(image: Image.Image) -> None:
    assert len(image.getexif()) == 0
    for key in ("exif", "xmp", "icc_profile"):
        assert key not in image.info


@pytest.mark.parametrize(
    ("image_format", "params"),
    [
        ("JPEG", {"exif": exif_with_location(), "icc_profile": b"dummy-icc"}),
        ("PNG", {"exif": exif_with_location()}),
        ("GIF", {}),
        ("WEBP", {"exif": exif_with_location(), "xmp": b"<x:xmpmeta/>"}),
    ],
)
def test_large_image_is_resized_to_webp_without_metadata(image_format, params):
    source = encode(Image.new("RGB", (3000, 1500), RED), image_format, **params)

    display, thumbnail = images.convert(source)

    display_image = open_webp(display)
    thumbnail_image = open_webp(thumbnail)
    assert display_image.size == (2048, 1024)
    assert thumbnail_image.size == (400, 200)
    assert_no_metadata(display_image)
    assert_no_metadata(thumbnail_image)


def test_source_has_metadata_to_be_removed():
    source = encode(Image.new("RGB", (30, 20), RED), "JPEG", exif=exif_with_location())

    assert GPS_INFO in Image.open(io.BytesIO(source)).getexif()


def test_portrait_image_is_limited_by_its_height():
    source = encode(Image.new("RGB", (1000, 3000), RED), "PNG")

    display, thumbnail = images.convert(source)

    assert open_webp(display).height == 2048
    assert open_webp(thumbnail).height == 400


def test_small_image_keeps_its_size():
    source = encode(Image.new("RGB", (300, 200), RED), "PNG")

    display, thumbnail = images.convert(source)

    assert open_webp(display).size == (300, 200)
    assert open_webp(thumbnail).size == (300, 200)


def test_exif_orientation_is_applied_to_pixels():
    # 左半分が赤、右半分が青の横長の画像。時計回りに90度回すと、上が赤、下が青の縦長になる
    image = Image.new("RGB", (200, 100), BLUE)
    image.paste(RED, (0, 0, 100, 100))
    exif = Image.Exif()
    exif[ORIENTATION] = ORIENTATION_ROTATE_90_CW
    source = encode(image, "JPEG", exif=exif, quality=95)

    display, _ = images.convert(source)

    result = open_webp(display).convert("RGB")
    assert result.size == (100, 200)
    assert_close(result.getpixel((50, 20)), RED)
    assert_close(result.getpixel((50, 180)), BLUE)
    assert_no_metadata(open_webp(display))


def test_animated_gif_uses_first_frame():
    frames = [Image.new("RGB", (100, 100), color) for color in (RED, BLUE)]
    output = io.BytesIO()
    frames[0].save(output, format="GIF", save_all=True, append_images=frames[1:], duration=100)

    display, _ = images.convert(output.getvalue())

    assert_close(open_webp(display).convert("RGB").getpixel((50, 50)), RED)


def test_mpo_uses_first_image_and_drops_metadata():
    exif = exif_with_location()
    exif[ORIENTATION] = ORIENTATION_ROTATE_90_CW
    images_in_file = [Image.new("RGB", (200, 100), color) for color in (RED, BLUE)]
    output = io.BytesIO()
    images_in_file[0].save(
        output, format="MPO", save_all=True, append_images=images_in_file[1:], exif=exif
    )
    source = output.getvalue()
    assert Image.open(io.BytesIO(source)).format == "MPO"

    display, thumbnail = images.convert(source)

    result = open_webp(display)
    assert result.size == (100, 200)
    assert_close(result.convert("RGB").getpixel((50, 100)), RED)
    assert_no_metadata(result)
    assert_no_metadata(open_webp(thumbnail))


def test_transparency_is_kept():
    source = encode(Image.new("RGBA", (100, 100), (255, 0, 0, 0)), "PNG")

    display, _ = images.convert(source)

    assert open_webp(display).mode == "RGBA"


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(b"%PDF-1.4\n%%EOF\n", id="pdf"),
        pytest.param(b"\x00\x00\x00\x18ftypmp42" + bytes(64), id="mp4"),
        pytest.param(b"not an image", id="text"),
        pytest.param(b"", id="empty"),
        pytest.param(encode(Image.new("RGB", (10, 10)), "BMP"), id="bmp"),
        pytest.param(encode(Image.new("RGB", (500, 500)), "JPEG")[:200], id="truncated-jpeg"),
    ],
)
def test_file_that_is_not_an_accepted_image_is_rejected(source):
    with pytest.raises(images.UnreadableFileError):
        images.convert(source)


def assert_close(actual: tuple[int, ...], expected: tuple[int, ...], tolerance: int = 40) -> None:
    assert all(abs(a - e) <= tolerance for a, e in zip(actual, expected, strict=True)), actual
