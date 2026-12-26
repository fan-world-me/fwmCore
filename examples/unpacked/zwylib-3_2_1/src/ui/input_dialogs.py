import asyncio
from typing import Callable, Any, Generic

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment

from java import dynamic_proxy
from android.text import InputType
from android.util import TypedValue
from android.widget import LinearLayout
from android.content import DialogInterface
from org.telegram.messenger import AndroidUtilities, LocaleController
from org.telegram.ui.Cells import CheckBoxCell
from org.telegram.ui.ActionBar import AlertDialog, Theme
from org.telegram.ui.Components import EditTextBoldCursor, LayoutHelper

from ..core.locales import L
from ..core.meta import T
from ..utils.async_tools import safe_call, safe_set_future_result
from .constants import MATCH_PARENT, WRAP_CONTENT
from .listeners import ViewClickListener, DialogButtonClickListener


class BaseInputDialog(Generic[T]):
    def __init__(self):
        self.edit_text: EditTextBoldCursor | None = None
        self.container: LinearLayout | None = None

    def create_checkbox(self, context, label: str, is_checked: bool, divider: bool, on_click_extra=None):
        cell = CheckBoxCell(context, 1)
        cell.setBackgroundDrawable(Theme.getSelectorDrawable(False))
        cell.setText(label, "", is_checked, divider)

        p_left = AndroidUtilities.dp(16) if LocaleController.isRTL else AndroidUtilities.dp(8)
        p_right = AndroidUtilities.dp(8) if LocaleController.isRTL else AndroidUtilities.dp(16)
        cell.setPadding(p_left, 0, p_right, 0)

        def on_click(_):
            cell.setChecked(not cell.isChecked(), True)
            if on_click_extra:
                on_click_extra(cell.isChecked())

        cell.setOnClickListener(ViewClickListener(on_click))
        return cell

    async def show_impl(
            self,
            title: str,
            initial_text: str = "",
            hint: str = "",
            on_build_view: Callable[[LinearLayout, Any, Any], None] = None,
            get_result: Callable[[], T] = None
    ) -> T | None:
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        def resolve(result):
            safe_set_future_result(future, result)

        def show_dialog_on_ui():
            fragment = get_last_fragment()
            get_themed_color = fragment.getThemedColor
            context = fragment.getParentActivity()

            builder = AlertDialog.Builder(context)
            builder.setTitle(title)

            self.container = LinearLayout(context)
            self.container.setOrientation(LinearLayout.VERTICAL)

            self.edit_text = EditTextBoldCursor(context)
            self.edit_text.lineYFix = True
            self.edit_text.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 18)
            self.edit_text.setText(initial_text)
            self.edit_text.setTextColor(get_themed_color(Theme.key_dialogTextBlack))
            self.edit_text.setHintColor(get_themed_color(Theme.key_groupcreate_hintText))
            self.edit_text.setHintText(hint)
            self.edit_text.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE)
            self.edit_text.setCursorColor(get_themed_color(Theme.key_windowBackgroundWhiteInputFieldActivated))
            self.edit_text.setLineColors(
                get_themed_color(Theme.key_windowBackgroundWhiteInputField),
                get_themed_color(Theme.key_windowBackgroundWhiteInputFieldActivated),
                get_themed_color(Theme.key_text_RedRegular)
            )
            self.edit_text.setBackgroundDrawable(None)
            self.edit_text.setPadding(0, AndroidUtilities.dp(6), 0, AndroidUtilities.dp(6))

            self.container.addView(self.edit_text, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 24, 0, 24, 10))

            if on_build_view:
                safe_call(on_build_view, self.container, context, get_themed_color)

            builder.setView(self.container)
            builder.setWidth(AndroidUtilities.dp(INPUT_DIALOG_WIDTH_DP))

            def on_done(_, __):
                res = get_result() if get_result else self.edit_text.getText().toString()
                resolve(res)
                dialog.dismiss()

            builder.setPositiveButton(L.alert_done, DialogButtonClickListener(on_done))
            builder.setNegativeButton(L.alert_cancel, DialogButtonClickListener(lambda _, __: dialog.dismiss()))

            dialog = builder.create()
            dialog.setDismissDialogByButtons(False)
            dialog.setOnDismissListener(self.DismissListener(self.edit_text, resolve))
            dialog.setOnShowListener(self.ShowListener(self.edit_text))
            dialog.show()

        run_on_ui_thread(show_dialog_on_ui)
        return await future

    _show_impl = show_impl

    class DismissListener(dynamic_proxy(DialogInterface.OnDismissListener)):
        def __init__(self, edit_text, resolve):
            super().__init__()
            self.edit_text = edit_text
            self.resolve = resolve

        def onDismiss(self, _):
            AndroidUtilities.hideKeyboard(self.edit_text)
            self.resolve(None)

    class ShowListener(dynamic_proxy(DialogInterface.OnShowListener)):
        def __init__(self, edit_text):
            super().__init__()
            self.edit_text = edit_text

        def onShow(self, _):
            self.edit_text.requestFocus()
            self.edit_text.setSelection(self.edit_text.length())
            AndroidUtilities.showKeyboard(self.edit_text)


class StringInputDialog(BaseInputDialog[str]):
    @classmethod
    async def show(cls, title: str, initial_text="", hint="") -> str | None:
        return await cls().show_impl(title=title, initial_text=initial_text, hint=hint)


INPUT_DIALOG_WIDTH_DP = 292
