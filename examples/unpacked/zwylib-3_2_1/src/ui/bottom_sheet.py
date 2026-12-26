import threading
from typing import Callable, Any

from android_utils import run_on_ui_thread
from client_utils import get_last_fragment, get_media_data_controller

from android.os import Looper
from android.util import TypedValue
from android.view import Gravity
from android.widget import LinearLayout, FrameLayout, TextView
from org.telegram.messenger import AndroidUtilities
from org.telegram.messenger.utils import ViewOutlineProviderImpl
from org.telegram.ui.ActionBar import Theme, BottomSheet as JBottomSheet
from org.telegram.ui.Components import LayoutHelper, BackupImageView, LineProgressView

from ..utils.async_tools import safe_call
from ..utils.deprecation import deprecate
from ..utils.java_utils import PyRunnable
from ..utils.logs import logger
from .constants import MATCH_PARENT, WRAP_CONTENT


class BottomSheet:
    def __init__(
            self,
            title: str,
            description: str | None,
            sticker: str,
            worker: Callable[["BottomSheet"], None],
            on_finish: "Callable[[BottomSheet], None] | None" = None,
            on_dismiss: "Callable[[BottomSheet], None] | None" = None,
    ):
        self.title = title
        self.description = description
        self.worker = worker
        self.finish_listener = on_finish
        self.dismiss_listener = on_dismiss

        self.dismissed = False
        self.sheet = None
        self.description_view = None
        self.progress_view = None

        try:
            run_on_ui_sync(lambda: self.build(sticker))
        except Exception:
            logger.error("Failed to create BottomSheet:", exc_info=True)

    def on_dismiss(self):
        self.dismissed = True
        safe_call(self.dismiss_listener, self)

    def build(self, sticker: str):
        context = get_last_fragment().getParentActivity()

        self.sheet = JBottomSheet(context, False)
        self.sheet.fixNavigationBar()

        root = LinearLayout(context)
        root.setOrientation(LinearLayout.VERTICAL)
        root.setPadding(0, AndroidUtilities.dp(18), 0, AndroidUtilities.dp(18))

        try:
            sticker_pack_name, sticker_index = sticker.split("/")
            image_container = FrameLayout(context)
            image_container.clipChildren = False
            image_container.clipToPadding = False

            image_view = BackupImageView(context)
            image_view.outlineProvider = ViewOutlineProviderImpl.boundsWithRoundRect(AndroidUtilities.dpf2(12.0))
            image_view.clipToOutline = True
            image_view.imageReceiver.setAutoRepeat(1)
            image_container.addView(image_view, LayoutHelper.createFrame(SHEET_STICKER_SIZE_DP, SHEET_STICKER_SIZE_DP, Gravity.CENTER))

            root.addView(image_container, LayoutHelper.createFrame(MATCH_PARENT, float(WRAP_CONTENT)))

            get_media_data_controller().setPlaceholderImageByIndex(image_view, sticker_pack_name, int(sticker_index), SHEET_STICKER_FILTER)
        except Exception:
            logger.error(f"Failed to set '{sticker}' sticker in BottomSheet:", exc_info=True)

        title_view = TextView(context)
        title_view.setText(self.title)
        title_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20.0)
        title_view.setTypeface(AndroidUtilities.bold())
        title_view.setGravity(Gravity.CENTER_HORIZONTAL)
        title_view.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlackText))
        root.addView(title_view, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, Gravity.CENTER_HORIZONTAL, 40, 15, 40, 0))

        self.progress_view = LineProgressView(context)
        self.progress_view.setProgressColor(Theme.getColor(Theme.key_featuredStickers_addButton))
        self.progress_view.setBackColor(Theme.getColor(Theme.key_windowBackgroundGray))
        root.addView(self.progress_view, LayoutHelper.createLinear(MATCH_PARENT, 5, Gravity.CENTER_HORIZONTAL, 45, 25, 45, 0))

        self.description_view = TextView(context)
        self.description_view.setText(self.description)
        self.description_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.0)
        self.description_view.setGravity(Gravity.CENTER_HORIZONTAL)
        self.description_view.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteGrayText))
        root.addView(self.description_view, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, Gravity.CENTER_HORIZONTAL, 35, 10, 35, 10))

        self.sheet.setCustomView(root)
        self.sheet.setCanDismissWithSwipe(False)
        self.sheet.setCanDismissWithTouchOutside(False)
        self.sheet.setCancelable(False)
        self.sheet.setOnDismissListener(PyRunnable(self.on_dismiss))

    def show(self):
        if self.sheet is None:
            logger.warning("BottomSheet was not created or is already finished.")
            return
        run_on_ui_thread(self.sheet.show)

    def start_worker(self):
        safe_call(self.worker, self)

    def update_status(self, progress: float, text: str):
        progress_view, description_view = self.progress_view, self.description_view
        if progress_view is None or description_view is None:
            return

        def update():
            progress_view.setProgress(min(progress, 1.0), True)
            description_view.setText(text)

        run_on_ui_thread(update)

    def finish(self):
        sheet, self.sheet = self.sheet, None
        if sheet is not None:
            run_on_ui_thread(sheet.dismiss)
        safe_call(self.finish_listener, self)

    @property
    @deprecate("BottomSheet.dismissed", name="BottomSheet.dissmissed")
    def dissmissed(self) -> bool:
        return self.dismissed

    @dissmissed.setter
    @deprecate("BottomSheet.dismissed", name="BottomSheet.dissmissed")
    def dissmissed(self, value: bool):
        self.dismissed = value


def run_on_ui_sync(fn: Callable[[], Any], timeout: float = 5.0) -> Any:
    if Looper.myLooper() == Looper.getMainLooper():
        return fn()

    done = threading.Event()
    outcome = {}

    def wrapper():
        try:
            outcome["result"] = fn()
        except Exception as e:
            outcome["error"] = e
        finally:
            done.set()

    run_on_ui_thread(wrapper)
    if not done.wait(timeout):
        raise TimeoutError("UI thread did not run the task in time.")
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("result")


SHEET_STICKER_SIZE_DP = 144
SHEET_STICKER_FILTER = "150_150"
