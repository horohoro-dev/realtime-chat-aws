from importlib import import_module

from django.apps import AppConfig


class RoomsConfig(AppConfig):
    name = "apps.rooms"

    def ready(self) -> None:
        # シグナルの受け手を登録する。モデルを読むので、アプリの準備ができてから読み込む
        import_module("apps.rooms.signals")
