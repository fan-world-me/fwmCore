from android_utils import run_on_ui_thread

from java.lang.ref import WeakReference
from android.text import SpannableStringBuilder
from org.telegram.messenger import BirthdayController, NotificationCenter, UserConfig
from org.telegram.ui import DialogsActivity

from ..autoupdate.history import UpdateEntry, update_history
from ..core.locales import L
from ..core import state
from ..prefs.entries import S
from ..utils.hooks import Hooks, Reflection
from ..utils.logs import logger
from .bulletin import bulletin
from .listeners import ViewClickListener, ViewLongClickListener
from .popup import PopupMenuBuilder, PopupMenuItem
from .updates_sheet import UpdatesSheet, open_settings_link, version_change_text, SETTINGS_URL


def install_updates_pill() -> bool:
    global enabled
    method = get_hint_method()
    if method is None or not Hooks.hook_after(method, on_update_dialogs_hint):
        return False
    enabled = True
    update_history.add_listener(refresh_updates_pill)
    refresh_updates_pill()
    return True


def get_hint_method():
    return Reflection.find_method_by_args_count(DialogsActivity.getClass(), "updateDialogsHint", 0)


def on_update_dialogs_hint(param):
    activity = param.thisObject
    cell = Reflection.get_private_field(activity, "dialogsHintCell")
    panel = Reflection.get_private_field(activity, "topPanelLayout")
    if cell is None or panel is None:
        return

    cell.setOnLongClickListener(None)
    cell.setLongClickable(False)
    if not is_main_list(activity):
        return
    remember(activity)

    if not enabled or not S.au_show_pill.get() or not S.enable_autoupdates.get():
        return
    if panel.isViewVisible(cell) and shows_important_hint(activity):
        return

    pending = update_history.pending(include_seen=False)
    blocked = update_history.blocked(include_seen=False)
    text = build_pill_text(pending, update_history.unseen_installed(), update_history.is_explained(), blocked)
    if text is None:
        return

    cell.clear()
    cell.setText(*text)
    cell.setOnClickListener(ViewClickListener(lambda _: on_click()))
    cell.setOnCloseListener(ViewClickListener(lambda _: on_close()))
    cell.setOnLongClickListener(ViewLongClickListener(lambda view, has_pending=bool(pending): show_menu(view, has_pending)))
    panel.setViewVisible(cell, True)


def shows_important_hint(activity) -> bool:
    controller = activity.getMessagesController()
    if controller.isFrozen() or controller.customPendingSuggestion is not None:
        return True
    if any(controller.pendingSuggestions.contains(name) for name in IMPORTANT_SUGGESTIONS):
        return True
    birthdays = BirthdayController.getInstance(activity.getCurrentAccount())
    return birthdays.contains() and not controller.dismissedSuggestions.contains("BIRTHDAY_CONTACTS_TODAY")


def remember(activity):
    for ref in list(activities):
        known = ref.get()
        if known is None:
            activities.remove(ref)
        elif known.equals(activity):
            return
    activities.append(WeakReference(activity))
    del activities[:-MAX_ACTIVITIES]


def is_main_list(activity) -> bool:
    if activity.isInPreviewMode():
        return False
    if Reflection.get_private_field(activity, "folderId") or Reflection.get_private_field(activity, "initialDialogsType"):
        return False
    if Reflection.get_private_field(activity, "communityId"):
        return False
    sliding = Reflection.get_private_field(activity, "rightSlidingDialogContainer")
    if sliding is not None and sliding.hasFragment():
        return False
    search = Reflection.get_private_field(activity, "animatorSearchVisible")
    return not (search is not None and search.getValue())


def build_pill_text(
        pending: list[UpdateEntry], installed: list[UpdateEntry], explained: bool, blocked: list[UpdateEntry] = ()
) -> tuple[str, SpannableStringBuilder] | None:
    if pending:
        entries, title = pending, L.au_pill_pending_title(count=len(pending))
    elif blocked:
        entries, title = blocked, L.au_pill_blocked_title(count=len(blocked))
    elif installed:
        entries, title = installed, L.au_pill_installed_title(count=len(installed))
    else:
        return None

    subtitle = SpannableStringBuilder()
    for index, entry in enumerate(entries[:MAX_PILL_LINES]):
        subtitle.append(f"{', ' if index else ''}{entry.name} ")
        subtitle.append(version_change_text(entry))
    if len(entries) > MAX_PILL_LINES:
        subtitle.append(" " + L.au_pill_more(count=len(entries) - MAX_PILL_LINES))
    if not explained:
        subtitle.append("\n" + L.au_pill_explain)
    return title, subtitle


def on_click():
    update_history.mark_explained()
    UpdatesSheet.show()


def on_close():
    update_history.mark_explained()
    update_history.mark_all_seen()


def show_menu(view, has_pending: bool):
    update_history.mark_explained()
    menu = PopupMenuBuilder(view)
    menu.add_item(PopupMenuItem(L.au_menu_check_now, check_now, "msg_retry"))
    menu.add_item(PopupMenuItem(L.au_menu_settings, lambda: open_settings_link(SETTINGS_URL), "msg_settings"))
    if has_pending:
        menu.add_item(PopupMenuItem(L.au_menu_snooze, snooze, "msg_mute"))
    menu.add_item(PopupMenuItem(L.au_menu_never, never_show, "msg_cancel", is_red=True))
    menu.show()


def check_now():
    if state.autoupdater is None:
        bulletin.show_error(L.au_not_initialised)
        return
    state.autoupdater.force_update_check()
    bulletin.show_info(L.force_update_check_started)


def snooze():
    update_history.mark_explained()
    update_history.snooze_pending()


def never_show():
    S.au_show_pill.set(False)
    update_history.mark_explained()
    refresh_updates_pill()
    bulletin.show_info(L.au_banner_off)


def refresh_updates_pill():
    run_on_ui_thread(refresh_on_ui)


def refresh_on_ui():
    method = get_hint_method()
    if method is None:
        return
    if not activities:
        NotificationCenter.getInstance(UserConfig.selectedAccount).postNotificationName(NotificationCenter.unconfirmedAuthUpdate)
        return
    for ref in list(activities):
        activity = ref.get()
        if activity is None or activity.getFragmentView() is None:
            activities.remove(ref)
            continue
        try:
            method.invoke(activity)
        except Exception:
            logger.error("Failed to refresh the dialogs hint:", exc_info=True)


def uninstall_updates_pill():
    global enabled
    enabled = False
    update_history.remove_listener(refresh_updates_pill)
    refresh_updates_pill()


enabled = False
activities: list = []
MAX_ACTIVITIES = 4
MAX_PILL_LINES = 3
IMPORTANT_SUGGESTIONS = ("SETUP_PASSKEY", "PREMIUM_GRACE")
