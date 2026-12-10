"""pypdfium2 で PDF の1ページ目を画像にする。S3 には触らない。"""

import pypdfium2 as pdfium
from PIL import Image

# 1ページ目を、長い辺がこの画素数になる倍率で描く
RENDER_MAX_SIDE = 400


class UnreadableFileError(Exception):
    """中身を、添付の種類のファイルとして読めない。

    Step Functions は、Lambda の例外のクラスの名前をエラーの名前として受ける。
    このエラーは再試行しても結果が変わらないので、再試行の対象にしない。
    """


def render_first_page(data: bytes) -> Image.Image:
    """PDF のバイト列から、1ページ目の画像を作る。"""
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        raise UnreadableFileError("PDF として読めない") from error
    try:
        if len(document) == 0:
            raise UnreadableFileError("PDF にページがない")
        page = document[0]
        width, height = page.get_size()
        if min(width, height) <= 0:
            raise UnreadableFileError("1ページ目の大きさが0")
        bitmap = page.render(scale=RENDER_MAX_SIDE / max(width, height))
        # PDF を閉じた後も使えるよう、画素を写した画像を返す
        return bitmap.to_pil().convert("RGB")
    except pdfium.PdfiumError as error:
        raise UnreadableFileError("1ページ目を画像にできない") from error
    finally:
        document.close()
