from android_utils import run_on_ui_thread
from client_utils import get_last_fragment, get_media_data_controller

from java import jclass
from android.graphics import Rect
from android.graphics.drawable import ColorDrawable, Drawable, LayerDrawable
from android.text import SpannableStringBuilder, Spanned, TextUtils
from android.text.style import StrikethroughSpan
from android.util import TypedValue
from android.view import Gravity, View
from android.widget import FrameLayout, LinearLayout, ScrollView, TextView
from org.telegram.messenger import AndroidUtilities
from org.telegram.messenger.browser import Browser
from org.telegram.ui.ActionBar import Theme, BottomSheet as JBottomSheet
from org.telegram.ui.Components import LayoutHelper, BackupImageView, CheckBox2
from org.telegram.ui.Stories.recorder import ButtonWithCounterView
from com.exteragram.messenger.utils.text import LocaleUtils

from ..autoupdate.files import REQUIREMENT_APP, REQUIREMENT_LIB
from ..autoupdate.history import UpdateEntry, update_history
from ..autoupdate.install import install_pending_updates
from ..autoupdate.signing import BLOCK_REASON_SIGNATURE, BLOCK_REASON_UNSIGNED
from ..core.locales import L
from ..core.meta import __id__
from ..utils.async_tools import async_manager
from ..utils.java_utils import PyRunnable
from ..utils.logs import logger
from ..utils.plugin import PluginRegistry
from .bulletin import bulletin
from .constants import MATCH_PARENT, WRAP_CONTENT
from .listeners import ViewClickListener


def open_settings_link(url: str):
    fragment = get_last_fragment()
    activity = fragment.getParentActivity() if fragment is not None else None
    if activity is None:
        return
    Browser.openUrl(activity, url)


class UpdatesSheet:
    def __init__(self):
        self.sheet: JBottomSheet | None = None
        self.pending = update_history.pending()
        self.blocked = update_history.blocked()
        self.installed = list(reversed(update_history.installed()))
        self.selected = {entry.plugin_id for entry in self.pending}
        self.secondary_button: ButtonWithCounterView | None = None

    @classmethod
    def show(cls):
        run_on_ui_thread(lambda: cls().show_on_ui())

    def show_on_ui(self):
        try:
            fragment = get_last_fragment()
            context = fragment.getParentActivity()
            self.sheet = JBottomSheet(context, False)
            self.sheet.fixNavigationBar(Theme.getColor(Theme.key_windowBackgroundGray))
            self.sheet.setBackgroundColor(Theme.getColor(Theme.key_windowBackgroundGray))
            self.sheet.setCustomView(self.build(context))
            self.sheet.show()
            if not self.pending:
                update_history.mark_all_seen()
        except Exception:
            logger.error("Failed to show the updates sheet:", exc_info=True)

    def build(self, context):
        content = LinearLayout(context)
        content.setOrientation(LinearLayout.VERTICAL)
        content.setPadding(0, AndroidUtilities.dp(16), 0, 0)

        if self.pending:
            title, hint = L.au_sheet_pending_title, L.au_sheet_pending_hint
        elif self.blocked:
            retryable = any(entry.reason in RETRYABLE_REASONS for entry in self.blocked)
            title, hint = L.au_sheet_blocked_title, L.au_sheet_blocked_hint if retryable else None
        elif self.installed:
            title, hint = L.au_sheet_installed_title, L.au_sheet_installed_hint
        else:
            title, hint = L.au_sheet_empty_title, L.au_sheet_empty_hint

        content.addView(make_text(context, title, 20, Theme.key_windowBackgroundWhiteBlackText, bold=True),
                        LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 21, 0, 21, 0))
        if hint:
            content.addView(make_text(context, hint, 14, Theme.key_windowBackgroundWhiteGrayText),
                            LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 21, 4, 21, 4))

        if self.pending:
            for entry in self.pending:
                content.addView(self.card(context, entry, checkable=True), section_params())
            if self.blocked:
                content.addView(section_header(context, L.au_sheet_blocked_header), section_header_params())
                for entry in self.blocked:
                    content.addView(self.card(context, entry, checkable=False), section_params())
            recent = self.installed[:MAX_RECENT_WITH_PENDING]
            if recent:
                content.addView(section_header(context, L.au_sheet_recent_header), section_header_params())
                content.addView(self.compact_section(context, recent), section_params())
        elif self.blocked:
            for entry in self.blocked:
                content.addView(self.card(context, entry, checkable=False), section_params())
            recent = self.installed[:MAX_RECENT_WITH_PENDING]
            if recent:
                content.addView(section_header(context, L.au_sheet_recent_header), section_header_params())
                content.addView(self.compact_section(context, recent), section_params())
        else:
            for entry in self.installed[:MAX_RECENT]:
                content.addView(self.card(context, entry, checkable=False), section_params())

        footer = LinearLayout(context)
        footer.setOrientation(LinearLayout.VERTICAL)
        footer.setBackground(bottom_backdrop(Theme.getColor(Theme.key_windowBackgroundGray)))
        footer.setPadding(0, AndroidUtilities.dp(BOTTOM_FADE), 0, AndroidUtilities.dp(GAP))
        self.add_buttons(context, footer)
        footer_height = measure_height(footer)

        scroll = ScrollView(context)
        scroll.setVerticalScrollBarEnabled(False)
        scroll.setClipToPadding(False)
        scroll.setPadding(0, 0, 0, footer_height)
        scroll.addView(content)

        container = FrameLayout(context)
        container.addView(scroll, LayoutHelper.createFrame(MATCH_PARENT, MATCH_PARENT))
        container.addView(footer, LayoutHelper.createFrame(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))

        root = LinearLayout(context)
        root.setOrientation(LinearLayout.VERTICAL)
        root.addView(container, LayoutHelper.createLinear(MATCH_PARENT, sheet_height(measure_height(content), footer_height)))
        return root

    def card(self, context, entry: UpdateEntry, checkable: bool):
        card = LinearLayout(context)
        card.setOrientation(LinearLayout.VERTICAL)
        card.setBackground(section_background(clickable=checkable))

        head = LinearLayout(context)
        head.setOrientation(LinearLayout.HORIZONTAL)
        head.setGravity(Gravity.CENTER_VERTICAL)
        head.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(12), AndroidUtilities.dp(16), AndroidUtilities.dp(12))

        if checkable:
            check_box = CheckBox2(context, 21)
            check_box.setColor(Theme.key_radioBackgroundChecked, Theme.key_checkboxDisabled, Theme.key_checkboxCheck)
            check_box.setDrawUnchecked(True)
            check_box.setDrawBackgroundAsArc(10)
            check_box.setChecked(entry.plugin_id in self.selected, False)
            head.addView(check_box, LayoutHelper.createLinear(24, 24, Gravity.CENTER_VERTICAL, 0, 0, 14, 0))

            def toggle(_, plugin_id=entry.plugin_id, box=check_box):
                if plugin_id in self.selected:
                    self.selected.discard(plugin_id)
                else:
                    self.selected.add(plugin_id)
                box.setChecked(plugin_id in self.selected, True)
                self.update_secondary_button(animated=True)

            card.setOnClickListener(ViewClickListener(toggle))

        self.add_plugin_header(context, head, entry, ICON_SIZE)
        card.addView(head, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

        text = blocked_reason_text(entry) if entry.reason else entry.localized_text()
        if not text:
            return card

        head.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(12), AndroidUtilities.dp(16), AndroidUtilities.dp(TEXT_GAP))
        card.addView(divider(context), divider_params(16))
        changelog = make_text(context, text, 15, Theme.key_windowBackgroundWhiteBlackText)
        texts = {"full": LocaleUtils.fullyFormatText(text, get_last_fragment(), PyRunnable(self.dismiss)), "collapsed": None}
        changelog.setText(texts["full"])
        changelog.setMovementMethod(AndroidUtilities.LinkMovementMethodMy())
        changelog.setLinkTextColor(Theme.getColor(Theme.key_dialogTextLink))
        changelog.setMaxLines(COLLAPSED_LINES)
        changelog.setEllipsize(TextUtils.TruncateAt.END)
        changelog.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(TEXT_GAP), AndroidUtilities.dp(16), AndroidUtilities.dp(14))
        changelog.setOnClickListener(ViewClickListener(lambda _, view=changelog: toggle_expanded(view, texts)))
        changelog.post(PyRunnable(lambda: add_ellipsis(changelog, texts)))
        card.addView(changelog, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))
        return card

    def update_secondary_button(self, animated: bool):
        if self.secondary_button is None:
            return
        if self.is_partial_selection():
            text, count = L.au_sheet_update_selected, len(self.selected)
        else:
            text, count = L.au_sheet_later, 0
        self.secondary_button.setText(text, animated)
        self.secondary_button.setCount(count, animated)

    def is_partial_selection(self) -> bool:
        return bool(self.selected) and len(self.selected) < len(self.pending)

    @staticmethod
    def add_plugin_header(context, row, entry: UpdateEntry, icon_size: int):
        icon = BackupImageView(context)
        icon.setRoundRadius(AndroidUtilities.dp(icon_radius_dp(icon_size)))
        set_plugin_icon(icon, entry.plugin_id)
        row.addView(icon, LayoutHelper.createLinear(icon_size, icon_size, Gravity.CENTER_VERTICAL, 0, 0, 12, 0))

        column = LinearLayout(context)
        column.setOrientation(LinearLayout.VERTICAL)
        name = make_text(context, entry.name, 16, Theme.key_windowBackgroundWhiteBlackText, bold=True, single_line=True)
        versions = make_text(context, "", 13, Theme.key_windowBackgroundWhiteGrayText, single_line=True)
        versions.setText(version_change_text(entry))
        for view in (name, versions):
            view.setIncludeFontPadding(False)
        column.addView(name, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))
        column.addView(versions, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 3, 0, 0))
        row.addView(column, LayoutHelper.createLinear(0, WRAP_CONTENT, 1.0, Gravity.CENTER_VERTICAL))

    def compact_section(self, context, entries: list[UpdateEntry]):
        section = LinearLayout(context)
        section.setOrientation(LinearLayout.VERTICAL)
        section.setBackground(section_background(clickable=False))
        for index, entry in enumerate(entries):
            if index:
                section.addView(divider(context), divider_params(16 + COMPACT_ICON_SIZE + 12))
            row = LinearLayout(context)
            row.setOrientation(LinearLayout.HORIZONTAL)
            row.setGravity(Gravity.CENTER_VERTICAL)
            row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(10), AndroidUtilities.dp(16), AndroidUtilities.dp(10))
            self.add_plugin_header(context, row, entry, COMPACT_ICON_SIZE)
            section.addView(row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))
        return section

    def add_buttons(self, context, footer):
        primary = ButtonWithCounterView(context, None)
        primary.setRound()
        if self.pending:
            primary.setText(L.au_sheet_update_all, False)
            primary.setOnClickListener(ViewClickListener(lambda _: self.install([entry.plugin_id for entry in self.pending])))
        else:
            primary.setText(L.au_sheet_close, False)
            primary.setOnClickListener(ViewClickListener(lambda _: self.dismiss()))
        footer.addView(primary, LayoutHelper.createLinear(MATCH_PARENT, 48, 0, GAP, 0, GAP, 0))

        if not self.pending:
            return

        self.secondary_button = ButtonWithCounterView(context, None)
        self.secondary_button.setRound()
        self.secondary_button.setNeutral()
        self.secondary_button.setOnClickListener(ViewClickListener(lambda _: self.on_secondary()))
        self.update_secondary_button(animated=False)
        footer.addView(self.secondary_button, LayoutHelper.createLinear(MATCH_PARENT, 48, 0, GAP, 8, GAP, 0))

    def install(self, plugin_ids: list[str]):
        if not plugin_ids:
            return
        self.dismiss()
        names = {entry.plugin_id: entry.name for entry in self.pending}
        bulletin.show_info(L.au_updating)
        async_manager.submit(install_and_report(plugin_ids, names), owner=__id__)

    def dismiss(self):
        if self.sheet is not None:
            self.sheet.dismiss()

    def on_secondary(self):
        if self.is_partial_selection():
            self.install(list(self.selected))
        else:
            self.later()

    def later(self):
        update_history.mark_all_seen()
        self.dismiss()


def blocked_reason_text(entry: UpdateEntry) -> str:
    if entry.reason == REQUIREMENT_APP:
        return L.au_blocked_app(required=entry.required, current=entry.current)
    if entry.reason == REQUIREMENT_LIB:
        return L.au_blocked_lib(required=entry.required, current=entry.current)
    if entry.reason == BLOCK_REASON_SIGNATURE:
        return L.au_blocked_signature
    if entry.reason == BLOCK_REASON_UNSIGNED:
        return L.au_blocked_unsigned
    return L.au_blocked_error


def version_change_text(entry: UpdateEntry) -> SpannableStringBuilder:
    text = SpannableStringBuilder(f"{entry.old_version} → {entry.new_version}")
    text.setSpan(StrikethroughSpan(), 0, len(entry.old_version), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    return text


def section_header(context, text: str) -> TextView:
    return make_text(context, text, 15, Theme.key_windowBackgroundWhiteBlueHeader, bold=True)


def section_header_params():
    return LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 21, 16, 21, 0)


def section_params():
    return LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, GAP, GAP, GAP, 0)


def measure_height(view: View) -> int:
    view.measure(
        View.MeasureSpec.makeMeasureSpec(AndroidUtilities.displaySize.x, View.MeasureSpec.EXACTLY),
        View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED),
    )
    return view.getMeasuredHeight()


def sheet_height(content_height: int, footer_height: int) -> int:
    limit = AndroidUtilities.displaySize.y * MAX_SCROLL_SHARE
    return int((min(content_height, limit) + footer_height) / AndroidUtilities.density) + 1


def bottom_backdrop(color: int) -> Drawable:
    fade = jclass("com.exteragram.messenger.utils.ui.UIUtil").createBottomFade(color)
    backdrop = LayerDrawable([fade, ColorDrawable(color)])
    backdrop.setLayerGravity(0, Gravity.TOP | Gravity.FILL_HORIZONTAL)
    backdrop.setLayerHeight(0, AndroidUtilities.dp(BOTTOM_FADE))
    backdrop.setLayerInsetTop(1, AndroidUtilities.dp(BOTTOM_FADE))
    return backdrop


def section_background(clickable: bool):
    radius = AndroidUtilities.dp(section_radius_dp())
    color = Theme.getColor(Theme.key_windowBackgroundWhite)
    if clickable:
        pressed = Theme.blendOver(color, Theme.getColor(Theme.key_listSelector))
        return Theme.createSimpleSelectorRoundRectDrawable(radius, color, pressed)
    return Theme.createRoundRectDrawable(radius, color)


def section_radius_dp() -> int:
    try:
        return int(jclass("com.exteragram.messenger.ExteraConfig").getSectionRadiusDp())
    except Exception:
        return FALLBACK_SECTION_RADIUS


def divider(context) -> View:
    view = View(context)
    view.setBackgroundColor(divider_color())
    return view


def divider_color() -> int:
    try:
        return Theme.getDividerColor(None)
    except Exception:
        return Theme.dividerPaint.getColor()


def divider_params(left_margin: int):
    params = LayoutHelper.createLinear(MATCH_PARENT, 1, left_margin, 0, 0, 0)
    params.height = 1
    return params


def make_text(context, text: str, size: float, color_key: int, bold=False, single_line=False) -> TextView:
    view = TextView(context)
    view.setText(text)
    view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size)
    view.setTextColor(Theme.getColor(color_key))
    if bold:
        view.setTypeface(AndroidUtilities.bold())
    if single_line:
        view.setSingleLine(True)
        view.setEllipsize(TextUtils.TruncateAt.END)
    return view


def add_ellipsis(view: TextView, texts: dict):
    layout = view.getLayout()
    if layout is None or layout.getLineCount() <= COLLAPSED_LINES:
        return
    full = texts["full"]
    line_start = layout.getLineStart(COLLAPSED_LINES - 1)
    end = layout.getLineEnd(COLLAPSED_LINES - 1)
    collapsed = SpannableStringBuilder(full.subSequence(0, end))
    if str(full.charAt(end - 1)) != "\n":
        cut = str(collapsed).rfind(" ", line_start)
        if cut > line_start:
            collapsed.delete(cut, collapsed.length())
    while collapsed.length() and str(collapsed.charAt(collapsed.length() - 1)).isspace():
        collapsed.delete(collapsed.length() - 1, collapsed.length())
    collapsed.append(ELLIPSIS)
    texts["collapsed"] = collapsed
    view.setText(collapsed)


def toggle_expanded(view: TextView, texts: dict):
    expand = view.getMaxLines() <= COLLAPSED_LINES
    view.setMaxLines(EXPANDED_LINES if expand else COLLAPSED_LINES)
    if texts["collapsed"] is not None:
        view.setText(texts["full"] if expand else texts["collapsed"])
    if expand:
        view.post(PyRunnable(lambda: reveal(view)))


def reveal(view: View):
    card = view.getParent()
    scroll = card
    while scroll is not None and not isinstance(scroll, ScrollView):
        scroll = scroll.getParent()
    covered = scroll.getPaddingBottom() if scroll is not None else 0
    card.requestRectangleOnScreen(Rect(0, 0, card.getWidth(), card.getHeight() + covered), False)


def icon_radius_dp(icon_size: int) -> int:
    return max(min(section_radius_dp() - 8, icon_size // 2), 8)


def set_plugin_icon(view: BackupImageView, plugin_id: str):
    plugin = PluginRegistry.get_plugin(plugin_id)
    has_icon = plugin is not None and plugin.getPack() is not None and plugin.getIndex() >= 0
    pack, index = (plugin.getPack(), plugin.getIndex()) if has_icon else ("exteraPlugins", 0)
    get_media_data_controller().setPlaceholderImageByIndex(view, pack, index, "100_100")


async def install_and_report(plugin_ids: list[str], names: dict[str, str]):
    failed = await install_pending_updates(plugin_ids)
    if failed:
        bulletin.show_error(L.au_updated_failed(names=", ".join(names.get(pid, pid) for pid in failed)))
    else:
        bulletin.show_success(L.au_updated_ok(count=len(plugin_ids)))


SETTINGS_URL = f"https://t.me/exteraSettings?p={__id__}"
GAP = 12
BOTTOM_FADE = 16
ICON_SIZE = 42
TEXT_GAP = 8
COMPACT_ICON_SIZE = 40
FALLBACK_SECTION_RADIUS = 16
COLLAPSED_LINES = 6
EXPANDED_LINES = 1000
ELLIPSIS = "…"
MAX_RECENT = 10
MAX_RECENT_WITH_PENDING = 3
MAX_SCROLL_SHARE = 0.6
RETRYABLE_REASONS = (REQUIREMENT_APP, REQUIREMENT_LIB)
