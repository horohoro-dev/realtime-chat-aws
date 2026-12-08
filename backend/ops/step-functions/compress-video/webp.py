"""切り出した1コマを、メタデータを持たないサムネイルの WebP にする。"""

import io

from PIL import Image

THUMBNAIL_MAX_SIDE = 400
WEBP_QUALITY = 80


def to_thumbnail_webp(image: Image.Image) -> bytes:
    """長い辺が 400px を超えるときだけ縦横の比を保って縮め、WebP にする。"""
    converted = image.convert("RGB")
    # 画素だけを新しい画像に写し、元の画像の info を持ち越さない
    thumbnail = Image.frombytes(converted.mode, converted.size, converted.tobytes())
    thumbnail.thumbnail((THUMBNAIL_MAX_SIDE, THUMBNAIL_MAX_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    thumbnail.save(output, format="WEBP", quality=WEBP_QUALITY)
    return output.getvalue()
