from dataclasses import dataclass
from typing import Callable

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder

from ..utils.logs import logger


@dataclass
class AlertButton:
    text: str
    on_click: Callable[[AlertDialogBuilder, int], None] | None = None
    type: int = AlertDialogBuilder.BUTTON_POSITIVE
    red: bool = False


class AlertDialog:
    def __init__(self, title: str, text: str, buttons: list[AlertButton]):
        self.text = text
        self.title = title
        self.buttons = buttons
        self.builder: AlertDialogBuilder | None = None

    def show(self):
        run_on_ui_thread(self.show_on_ui)

    def show_on_ui(self):
        try:
            builder = self.builder
            if builder and (dialog := builder.get_dialog()) and dialog.isShowing():
                logger.warning("Alert already shown.")
                return

            builder = AlertDialogBuilder(get_last_fragment().getParentActivity(), AlertDialogBuilder.ALERT_TYPE_MESSAGE)
            builder.create()
            dialog = builder.get_dialog()
            dialog.setTitle(self.title)
            dialog.setMessage(self.text)

            builder.set_cancelable(True)
            builder.set_canceled_on_touch_outside(True)

            for btn in self.buttons:
                if not btn:
                    continue

                match btn.type:
                    case AlertDialogBuilder.BUTTON_POSITIVE:
                        builder.set_positive_button(btn.text, btn.on_click)
                    case AlertDialogBuilder.BUTTON_NEGATIVE:
                        builder.set_negative_button(btn.text, btn.on_click)
                    case AlertDialogBuilder.BUTTON_NEUTRAL:
                        builder.set_neutral_button(btn.text, btn.on_click)

                if btn.red:
                    builder.make_button_red(btn.type)

            builder.show()
            self.builder = builder
            logger.debug("Alert created and shown.")
        except Exception:
            logger.error("Failed to show the alert:", exc_info=True)

    def dismiss(self):
        def do_on_ui_thread():
            self.builder.dismiss()
            self.builder = None

        if self.builder and (dialog := self.builder.get_dialog()) and dialog.isShowing():
            run_on_ui_thread(do_on_ui_thread)
            logger.debug("Alert was dismissed.")
