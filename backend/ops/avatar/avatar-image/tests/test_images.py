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
GREEN = (0, 255, 0)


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


def assert_close(actual: tuple[int, ...], expected: tuple[int, ...], tolerance: int = 40) -> None:
    assert all(abs(a - e) <= tolerance for a, e in zip(actual, expected, strict=True)), actual


@pytest.mark.parametrize(
    ("size", "expected_side"),
    [
        pytest.param((3000, 1500), 256, id="landscape"),
        pytest.param((1500, 3000), 256, id="portrait"),
        pytest.param((1000, 1000), 256, id="square"),
        pytest.param((256, 256), 256, id="exactly-256"),
        pytest.param((100, 100), 100, id="small-square"),
        pytest.param((300, 100), 100, id="short-side-below-256-landscape"),
        pytest.param((100, 300), 100, id="short-side-below-256-portrait"),
        pytest.param((500, 200), 200, id="short-side-below-256-wide"),
    ],
)
def test_output_is_square_and_not_upscaled(size, expected_side):
    source = encode(Image.new("RGB", size, RED), "PNG")

    result = open_webp(images.convert(source))

    assert result.size == (expected_side, expected_side)


def test_center_is_cropped():
    # 左が赤、中央が緑、右が青の横長の画像。正方形に切ると、中央の緑だけが残る
    image = Image.new("RGB", (300, 100), GREEN)
    image.paste(RED, (0, 0, 100, 100))
    image.paste(BLUE, (200, 0, 300, 100))

    result = open_webp(images.convert(encode(image, "PNG"))).convert("RGB")

    assert result.size == (100, 100)
    assert_close(result.getpixel((2, 50)), GREEN)
    assert_close(result.getpixel((97, 50)), GREEN)


@pytest.mark.parametrize(
    ("image_format", "params"),
    [
        ("JPEG", {"exif": exif_with_location(), "icc_profile": b"dummy-icc"}),
        ("PNG", {"exif": exif_with_location()}),
        ("GIF", {}),
        ("WEBP", {"exif": exif_with_location(), "xmp": b"<x:xmpmeta/>"}),
    ],
)
def test_metadata_is_not_carried_over(image_format, params):
    source = encode(Image.new("RGB", (800, 600), RED), image_format, **params)

    result = open_webp(images.convert(source))

    assert result.size == (256, 256)
    assert_no_metadata(result)


def test_source_has_metadata_to_be_removed():
    source = encode(Image.new("RGB", (30, 20), RED), "JPEG", exif=exif_with_location())

    assert GPS_INFO in Image.open(io.BytesIO(source)).getexif()


def test_exif_orientation_is_applied_before_cropping():
    # 左半分が赤、右半分が青の 200x100 の画像。時計回りに90度回すと上が赤、下が青の 100x200 になり、
    # 正方形に切ると 100x100 で、上の半分が赤、下の半分が青になる
    image = Image.new("RGB", (200, 100), BLUE)
    image.paste(RED, (0, 0, 100, 100))
    exif = exif_with_location()
    exif[ORIENTATION] = ORIENTATION_ROTATE_90_CW
    source = encode(image, "JPEG", exif=exif, quality=95)

    result = open_webp(images.convert(source))

    assert result.size == (100, 100)
    assert_close(result.convert("RGB").getpixel((50, 10)), RED)
    assert_close(result.convert("RGB").getpixel((50, 90)), BLUE)
    assert_no_metadata(result)


def test_animated_gif_uses_first_frame():
    frames = [Image.new("RGB", (100, 100), color) for color in (RED, BLUE)]
    output = io.BytesIO()
    frames[0].save(output, format="GIF", save_all=True, append_images=frames[1:], duration=100)

    result = open_webp(images.convert(output.getvalue()))

    assert_close(result.convert("RGB").getpixel((50, 50)), RED)


def test_animated_webp_uses_first_frame():
    frames = [Image.new("RGB", (100, 100), color) for color in (RED, BLUE)]
    source = encode(
        frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=100, lossless=True
    )
    assert getattr(Image.open(io.BytesIO(source)), "n_frames", 1) == 2

    result = open_webp(images.convert(source))

    assert not getattr(result, "is_animated", False)
    assert_close(result.convert("RGB").getpixel((50, 50)), RED)


def test_mpo_uses_first_image_and_drops_metadata():
    exif = exif_with_location()
    images_in_file = [Image.new("RGB", (200, 100), color) for color in (RED, BLUE)]
    output = io.BytesIO()
    images_in_file[0].save(
        output, format="MPO", save_all=True, append_images=images_in_file[1:], exif=exif
    )
    source = output.getvalue()
    assert Image.open(io.BytesIO(source)).format == "MPO"

    result = open_webp(images.convert(source))

    assert result.size == (100, 100)
    assert_close(result.convert("RGB").getpixel((50, 50)), RED)
    assert_no_metadata(result)


def test_transparency_is_kept():
    source = encode(Image.new("RGBA", (100, 100), (255, 0, 0, 0)), "PNG")

    assert open_webp(images.convert(source)).mode == "RGBA"


def test_image_over_pixel_limit_is_rejected(monkeypatch):
    monkeypatch.setattr(images, "MAX_PIXELS", 10_000)
    source = encode(Image.new("1", (101, 100)), "PNG")

    with pytest.raises(images.UnreadableFileError, match="画素数"):
        images.convert(source)


def test_image_at_pixel_limit_is_accepted(monkeypatch):
    monkeypatch.setattr(images, "MAX_PIXELS", 10_000)

    result = open_webp(images.convert(encode(Image.new("1", (100, 100)), "PNG")))

    assert result.size == (100, 100)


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
