"""プロフィール画像から、正方形の WebP を作る。S3 には触らない。"""

import io

from PIL import Image, ImageOps

AVATAR_SIDE = 256
WEBP_QUALITY = 80

# 受ける画素数の上限。Lambda のメモリは 1024 MB で、向きの補正、色の変換、バイト列への変換が
# 全体の大きさのコピーを作る。RGBA の 4 バイトで 3 コピー持っても収まる大きさにする
MAX_PIXELS = 40_000_000

# プロフィール画像で受ける Content-Type（image/jpeg、png、gif、webp）に当たる、Pillow の形式の名前。
# Pillow は、MPF（複数の画像）を持つ JPEG（スマートフォンの写真に多い）を MPO として開く
ACCEPTED_FORMATS = frozenset({"JPEG", "MPO", "PNG", "GIF", "WEBP"})

# Pillow は、壊れたファイルや読めない形式で、OSError 以外の例外も出す
_PILLOW_READ_ERRORS = (
    OSError,
    ValueError,
    SyntaxError,
    Image.DecompressionBombError,
    Image.DecompressionBombWarning,
)


class UnreadableFileError(Exception):
    """中身を、プロフィール画像のファイルとして読めない。

    再試行しても結果が変わらないので、呼び出し側は再試行しない。
    """


def convert(data: bytes) -> bytes:
    """画像のバイト列から、正方形の WebP のバイト列を作る。

    EXIF の向きを画素に反映し、中央を正方形に切る。短い辺が AVATAR_SIDE より大きいときだけ
    AVATAR_SIDE 四方に縮め、小さいときは大きくしない。
    EXIF、XMP、ICC プロファイルなどのメタデータは持ち越さない。
    GIF、アニメーションの WebP、MPO は1コマ目を使う。
    """
    square = _center_square(_open_upright(data))
    if square.width > AVATAR_SIDE:
        square = square.resize((AVATAR_SIDE, AVATAR_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    square.save(output, format="WEBP", quality=WEBP_QUALITY)
    return output.getvalue()


def _center_square(image: Image.Image) -> Image.Image:
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side))


def _open_upright(data: bytes) -> Image.Image:
    try:
        # Image.open の直後は1コマ目を指している
        image = Image.open(io.BytesIO(data))
        if image.format not in ACCEPTED_FORMATS:
            raise UnreadableFileError(f"画像の形式 {image.format} は受けない")
        if image.width * image.height > MAX_PIXELS:
            raise UnreadableFileError(f"画素数が上限 {MAX_PIXELS} を超える")
        return _pixels_only(ImageOps.exif_transpose(image))
    except _PILLOW_READ_ERRORS as error:
        raise UnreadableFileError("画像として読めない") from error


def _pixels_only(image: Image.Image) -> Image.Image:
    """画素だけを新しい画像に写す。元の画像の info と EXIF は付いてこない。"""
    has_alpha = image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )
    converted = image.convert("RGBA" if has_alpha else "RGB")
    return Image.frombytes(converted.mode, converted.size, converted.tobytes())
