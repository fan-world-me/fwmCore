from typing import Any

from android_utils import copy_to_clipboard
from ui.bulletin import BulletinHelper

from org.telegram.messenger import R

from ..core.locales import L
from ..utils.async_tools import async_manager
from .navigation import safe_open_message


def build_bulletin_helper(prefix: str | None = None) -> "InnerBulletinHelper":
    return InnerBulletinHelper(prefix)


class InnerBulletinHelper(BulletinHelper):
    def __init__(self, prefix: str | None = None):
        self.prefix = "" if not prefix or not prefix.strip() else f"{prefix}:"

    def show_info(self, message: str, fragment: Any | None = None):
        BulletinHelper.show_info(self.get_prefixed_text(message), fragment)

    def get_prefixed_text(self, text: str) -> str:
        return f"{self.prefix} {text}" if self.prefix else text

    def show_error(self, message: str, fragment: Any | None = None):
        BulletinHelper.show_simple(self.get_prefixed_text(message), R.raw.error, fragment)

    def show_success(self, message: str, fragment: Any | None = None):
        BulletinHelper.show_success(self.get_prefixed_text(message), fragment)

    def show_info_with_copy(self, message: str, copy_text: str):
        self.show_with_copy(message, str(copy_text), R.raw.info)

    def show_with_copy(self, message: str, text_to_copy: str, icon_res_id: int):
        BulletinHelper.show_with_button(
            self.get_prefixed_text(message),
            icon_res_id,
            L.copy_button,
            on_click=lambda: copy_to_clipboard(text_to_copy),
        )

    def show_error_with_copy(self, message: str, copy_text: str):
        self.show_with_copy(message, str(copy_text), R.raw.error)

    def show_success_with_copy(self, message: str, copy_text: str):
        self.show_with_copy(message, str(copy_text), R.raw.contact_check)

    def show_info_with_post_redirect(self, message: str, button_text: str, peer_id: int, message_id: int, topic_id=0, peer_username: str | None = None):
        self.show_with_post_redirect(message, button_text, peer_id, message_id, topic_id, peer_username, R.raw.info)

    def show_with_post_redirect(self, message: str, button_text: str, peer_id: int, message_id: int, topic_id=0, peer_username: str | None = None, icon_res_id: int=0):
        def open_post():
            async_manager.submit(safe_open_message(
                peer_id,
                message_id,
                topic_id,
                peer_username
            ))

        BulletinHelper.show_with_button(
            self.get_prefixed_text(message),
            icon_res_id,
            button_text,
            on_click=lambda: open_post(),
        )

    def show_error_with_post_redirect(self, message: str, button_text: str, peer_id: int, message_id: int, topic_id=0, peer_username: str | None = None):
        self.show_with_post_redirect(message, button_text, peer_id, message_id, topic_id, peer_username, R.raw.error)

    def show_success_with_post_redirect(self, message: str, button_text: str, peer_id: int, message_id: int, topic_id=0, peer_username: str | None = None):
        self.show_with_post_redirect(message, button_text, peer_id, message_id, topic_id, peer_username, R.raw.contact_check)


bulletin = build_bulletin_helper()
