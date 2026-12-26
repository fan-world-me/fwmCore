from dataclasses import dataclass
from typing import Callable

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment

from android.view import View
from org.telegram.messenger import ApplicationLoader
from org.telegram.ui.Components import ItemOptions

from ..utils.java_utils import PyRunnable
from ..utils.logs import logger


@dataclass
class PopupMenuItem:
    text: str
    on_click: Callable[[], None]
    icon: str
    is_red: bool = False


class PopupMenuBuilder:
    def __init__(self, view: View):
        self.view = view
        self.items: list[PopupMenuItem] = []

    def add_item(self, item: PopupMenuItem):
        self.items.append(item)

    def show(self):
        run_on_ui_thread(self.show_on_ui)

    def show_on_ui(self):
        try:
            fragment = get_last_fragment()
            builder = ItemOptions.makeOptions(fragment, self.view)

            for item in self.items:
                context = ApplicationLoader.applicationContext
                icon_res_id = context.getResources().getIdentifier(item.icon, "drawable", context.getPackageName())
                builder.add(icon_res_id, item.text, item.is_red, PyRunnable(item.on_click))

            builder.show()
        except Exception:
            logger.error("Failed to show the popup menu:", exc_info=True)
