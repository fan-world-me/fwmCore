import asyncio

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder

from android.widget import LinearLayout
from org.telegram.messenger import AndroidUtilities
from org.telegram.ui.Cells import RadioColorCell
from org.telegram.ui.ActionBar import Theme
from org.telegram.ui.Components import LayoutHelper

from ..core.locales import L
from ..utils.async_tools import safe_set_future_result
from .constants import MATCH_PARENT, WRAP_CONTENT
from .listeners import ViewClickListener


class SelectorDialog:
    @classmethod
    async def show(cls, title: str, items: list[str], current_index: int = -1) -> int | None:
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        def resolve(result):
            safe_set_future_result(future, result)

        def show_on_ui():
            fragment = get_last_fragment()
            if not fragment:
                resolve(None)
                return

            context = fragment.getParentActivity()

            builder = AlertDialogBuilder(context)
            builder.set_title(title)

            linear_layout = LinearLayout(context)
            linear_layout.setOrientation(LinearLayout.VERTICAL)

            def on_item_click(index: int):
                resolve(index)
                builder.dismiss()

            for i, item_text in enumerate(items):
                cell = RadioColorCell(context)
                cell.setPadding(AndroidUtilities.dp(4), 0, AndroidUtilities.dp(4), 0)
                cell.setCheckColor(
                    Theme.getColor(Theme.key_radioBackground),
                    Theme.getColor(Theme.key_dialogRadioBackgroundChecked)
                )
                cell.setTextAndValue(item_text, i == current_index)
                cell.setBackground(Theme.createSelectorDrawable(Theme.getColor(Theme.key_listSelector), 2))
                cell.setOnClickListener(ViewClickListener(
                    lambda _, idx=i: on_item_click(idx)
                ))

                linear_layout.addView(cell, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            builder.set_view(linear_layout)

            builder.set_negative_button(
                L.alert_cancel,
                lambda dialog_builder, which: dialog_builder.dismiss()
            )

            builder.set_on_dismiss_listener(lambda _: resolve(None))

            builder.create()
            builder.show()

        run_on_ui_thread(show_on_ui)
        return await future
