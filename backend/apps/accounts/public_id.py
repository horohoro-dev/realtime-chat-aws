import secrets

# 見間違えやすい 0、1、i、l、o を除いた数字と英小文字
PUBLIC_ID_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
PUBLIC_ID_LENGTH = 8


def new_public_id() -> str:
    """利用者の ID（User.username に入れる値）を作る。重複は呼び出し側が確かめる。"""
    return "".join(secrets.choice(PUBLIC_ID_ALPHABET) for _ in range(PUBLIC_ID_LENGTH))
