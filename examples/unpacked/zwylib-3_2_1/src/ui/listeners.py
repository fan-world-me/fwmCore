from typing import Callable

from java import dynamic_proxy
from android.view import View
from org.telegram.ui.ActionBar import AlertDialog

from ..utils.async_tools import safe_call


class ViewClickListener(dynamic_proxy(View.OnClickListener)):
    def __init__(self, callback: Callable[[View], None]):
        super().__init__()
        self.callback = callback

    def onClick(self, view: View):
        safe_call(self.callback, view)


class ViewLongClickListener(dynamic_proxy(View.OnLongClickListener)):
    def __init__(self, callback: Callable[[View], None]):
        super().__init__()
        self.callback = callback

    def onLongClick(self, view: View) -> bool:
        safe_call(self.callback, view)
        return True


class DialogButtonClickListener(dynamic_proxy(AlertDialog.OnButtonClickListener)):
    def __init__(self, callback: Callable[[AlertDialog, int], None]):
        super().__init__()
        self.callback = callback

    def onClick(self, dialog: AlertDialog, which: int):
        safe_call(self.callback, dialog, which)
