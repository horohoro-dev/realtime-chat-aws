"""画像から、表示用とサムネイルの WebP を作る。S3 には触らない。"""

import io

from PIL import Image, ImageOps

DISPLAY_MAX_SIDE = 2048
THUMBNAIL_MAX_SIDE = 400
WEBP_QUALITY = 80

# 添付で受ける Content-Type（image/jpeg、png、gif、webp）に当たる、Pillow の形式の名前。
# Pillow は、MPF（複数の画像）を持つ JPEG（スマートフォンの写真に多い）を MPO として開く
ACCEPTED_FORMATS = frozenset({"JPEG", "MPO", "PNG", "GIF", "WEBP"})

# Pillow は、壊れたファイルや読めない形式で、OSError 以外の例外も出す
_PILLOW_READ_ERRORS = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


class UnreadableFileError(Exception):
    """中身を、添付の種類のファイルとして読めない。

    Step Functions は、Lambda の例外のクラスの名前をエラーの名前として受ける。
    このエラーは再試行しても結果が変わらないので、再試行の対象にしない。
    """


def convert(data: bytes) -> tuple[bytes, bytes]:
    """画像のバイト列から、表示用とサムネイルの WebP のバイト列を作る。

    EXIF の向きを画素に反映し、EXIF、XMP、ICC プロファイルなどのメタデータは持ち越さない。
    GIF、アニメーションの WebP、MPO は1コマ目を使う。
    """
    image = _open_upright(data)
    return to_webp(image, DISPLAY_MAX_SIDE), to_webp(image, THUMBNAIL_MAX_SIDE)


def to_webp(image: Image.Image, max_side: int) -> bytes:
    """長い辺が max_side を超えるときだけ縦横の比を保って縮め、WebP にする。"""
    resized = image.copy()
    resized.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    resized.save(output, format="WEBP", quality=WEBP_QUALITY)
    return output.getvalue()


def _open_upright(data: bytes) -> Image.Image:
    try:
        # Image.open の直後は1コマ目を指している
        image = Image.open(io.BytesIO(data))
        if image.format not in ACCEPTED_FORMATS:
            raise UnreadableFileError(f"画像の形式 {image.format} は受けない")
        upright = ImageOps.exif_transpose(image)
    except _PILLOW_READ_ERRORS as error:
        raise UnreadableFileError("画像として読めない") from error
    return _pixels_only(upright)


def _pixels_only(image: Image.Image) -> Image.Image:
    """画素だけを新しい画像に写す。元の画像の info と EXIF は付いてこない。"""
    has_alpha = image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )
    converted = image.convert("RGBA" if has_alpha else "RGB")
    return Image.frombytes(converted.mode, converted.size, converted.tobytes())
