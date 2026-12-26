import asyncio
from asyncio import Future
from dataclasses import dataclass

from hook_utils import get_private_field, set_private_field
from android_utils import run_on_ui_thread
from client_utils import get_messages_controller, get_last_fragment
from base_plugin import MethodHook

from java import cast, dynamic_proxy
from android.os import Bundle
from org.telegram.tgnet import TLRPC
from org.telegram.messenger import ChatObject
from org.telegram.ui import LaunchActivity, GroupCreateActivity, DialogsActivity
from com.exteragram.messenger.utils.chats import ChatUtils
from de.robv.android.xposed import XC_MethodHook

from ..core.meta import __id__, get_plugin_id_from_stack
from ..utils.async_tools import safe_set_future_result, safe_set_future_exception
from ..utils.hooks import Hooks
from ..utils.java_utils import Callback1, iterable_to_arraylist, create_bundle
from ..utils.logs import logger
from .constants import DIALOGS_TYPE_ADD_USERS_TO


async def safe_open_message(peer_id: int, msg_id: int, topic_id=0, chat_username: str | None = None):
    if is_peer_known(peer_id):
        open_message(peer_id, msg_id, topic_id)
        return

    if not chat_username:
        logger.warning(f"Peer '{peer_id}' is unknown and no username was given.")
        return

    future = asyncio.get_running_loop().create_future()
    ChatUtils.getInstance().resolveChannel(
        chat_username,
        Callback1(lambda chat: safe_set_future_result(future, chat))
    )

    try:
        chat = await asyncio.wait_for(future, timeout=RESOLVE_TIMEOUT_S)
    except asyncio.TimeoutError:
        chat = None

    if chat is not None:
        open_message(peer_id, msg_id, topic_id)
    else:
        logger.error(f"Resolution failed for '{chat_username}'.")


def is_peer_known(peer_id: int) -> bool:
    controller = get_messages_controller()
    if peer_id > 0:
        return controller.getUser(peer_id) is not None

    chat = controller.getChat(-peer_id)
    return chat is not None and (not ChatObject.isChannel(chat) or chat.access_hash != 0)


def open_message(peer_id: int, msg_id: int, topic_id: int | None = None):
    run_on_ui_thread(lambda: open_message_on_ui(peer_id, msg_id, topic_id))


def open_message_on_ui(peer_id: int, msg_id: int, topic_id: int | None):
    fragment = get_last_fragment()
    if fragment is None or fragment.getParentActivity() is None:
        logger.warning(f"No fragment to open message {msg_id} of '{peer_id}' from.")
        return

    launch_activity = cast(LaunchActivity, fragment.getParentActivity())
    launch_activity.openMessage(
        peer_id,  # dialogId
        msg_id,  # messageId
        None,  # quote
        None,  # progress
        topic_id or 0,  # fromMessageId
        -1,  # quoteOffset
        None,  # task_id
        None,  # pollOption
    )


@dataclass
class PickedDialogs:
    users: list[int]
    chats: list[int]


@dataclass
class TopicKey:
    dialog_id: int
    topic_id: int


class DialogPicker:
    @classmethod
    async def pick_dialogs(cls, pre_picked: list[int] | None = None, chats_only=False, *, owner: str | None = None) -> PickedDialogs:
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        plugin_id = owner or get_plugin_id_from_stack(__id__)

        try:
            hooks = []
            args = Bundle()
            args.putBoolean("isAlwaysShare", True)
            args.putInt("chatAddType", 2)

            activity = GroupCreateActivity(args)
            activity.setDelegate(cls.PickerDelegate(future))
            if pre_picked:
                pre_picked = [-i for i in pre_picked]
                activity.select(iterable_to_arraylist(pre_picked, int_auto_convert=False), False, False)

            if chats_only:
                clazz = GroupCreateActivity.GroupCreateAdapter.getClass()
                for constructor in clazz.getConstructors():
                    hooks.append(Hooks.hook(plugin_id, constructor, cls.GroupCreateAdapterHook()))

            method = activity.getClass().getDeclaredMethod("onFragmentDestroy")
            hooks.append(Hooks.hook(plugin_id, method, cls.OnFragmentDestroyHook(future, hooks, activity, plugin_id)))

            run_on_ui_thread(lambda: get_last_fragment().presentFragment(activity))
        except Exception as e:
            safe_set_future_exception(future, e)

        try:
            return await future
        finally:
            cls.unhook_all(hooks, plugin_id)

    class PickerDelegate(dynamic_proxy(GroupCreateActivity.GroupCreateActivityDelegate)):
        def __init__(self, future: Future):
            super().__init__()
            self.future = future

        def didSelectUsers(self, _, __, ids):
            if self.future.done():
                return

            try:
                picked = PickedDialogs([], [])
                for i in ids.toArray():
                    if i < 0:
                        picked.chats.append(-i)
                    else:
                        picked.users.append(i)

                safe_set_future_result(self.future, picked)
            except Exception as e:
                safe_set_future_exception(self.future, e)

    class GroupCreateAdapterHook(MethodHook):
        def after_hooked_method(self, param: XC_MethodHook.MethodHookParam):
            try:
                adapter = param.thisObject
                contacts = get_private_field(adapter, "contacts")
                new_contacts = iterable_to_arraylist(filter(lambda i: isinstance(i, TLRPC.Chat), contacts.toArray()))
                set_private_field(adapter, "contacts", new_contacts)
                logger.debug("Filtered contacts out.")
            except Exception:
                logger.error("Failed to filter contacts in the dialog picker:", exc_info=True)

    class OnFragmentDestroyHook(MethodHook):
        def __init__(self, future: Future, hooks: list, activity, plugin_id: str):
            self.future = future
            self.hooks = hooks
            self.activity = activity
            self.plugin_id = plugin_id

        def after_hooked_method(self, param: XC_MethodHook.MethodHookParam):
            if not param.thisObject.equals(self.activity):
                return

            try:
                DialogPicker.unhook_all(self.hooks, self.plugin_id)
                safe_set_future_exception(self.future, Exception("Cancelled."))
            except Exception:
                logger.error("Failed to finish the dialog picker:", exc_info=True)

    @staticmethod
    def unhook_all(hooks: list, plugin_id: str):
        while hooks:
            unhook = hooks.pop()
            if unhook is not None:
                Hooks.unhook(unhook, plugin_id)

    @classmethod
    async def pick_chat(cls, groups=True, channels=True, topics=False, *, owner: str | None = None) -> TopicKey:
        future = asyncio.get_running_loop().create_future()
        plugin_id = owner or get_plugin_id_from_stack(__id__)

        try:
            hooks = []
            args = create_bundle({
                "dialogsType": DIALOGS_TYPE_ADD_USERS_TO,
                "onlySelect": True,
                "canSelectTopics": topics,
                "allowSwitchAccount": False,
                "allowGlobalSearch": True,
                "allowUsers": False,
                "allowBots": False,
                "allowChannels": channels,
                "allowLegacyGroups": groups,
                "allowMegagroups": groups,
                "allowGroups": groups,
            })

            activity = DialogsActivity(args)
            activity.setDelegate(cls.ChatsPickerDelegate(future))

            method = activity.getClass().getDeclaredMethod("onFragmentDestroy")
            hooks.append(Hooks.hook(plugin_id, method, cls.OnFragmentDestroyHook(future, hooks, activity, plugin_id)))

            run_on_ui_thread(lambda: get_last_fragment().presentFragment(activity))
        except Exception as e:
            safe_set_future_exception(future, e)

        try:
            return await future
        finally:
            cls.unhook_all(hooks, plugin_id)

    class ChatsPickerDelegate(dynamic_proxy(DialogsActivity.DialogsActivityDelegate)):
        def __init__(self, future: Future):
            super().__init__()
            self.future = future

        # noinspection PyPep8Naming, PyUnusedLocal
        def didSelectDialogs(self, fragment, dids, message, param, notify, scheduleDate, scheduleRepeatPeriod, topicsFragment) -> bool:
            if self.future.done():
                return True

            try:
                j_topic_key = dids.get(0)
                dialog_id = j_topic_key.dialogId
                topic_id = j_topic_key.topicId

                safe_set_future_result(self.future, TopicKey(-dialog_id, topic_id))

                run_on_ui_thread(lambda: get_last_fragment().finishFragment(not bool(topic_id)))
                if topic_id:
                    run_on_ui_thread(lambda: get_last_fragment().finishFragment(True))
            except Exception as e:
                safe_set_future_exception(self.future, e)
            return True


RESOLVE_TIMEOUT_S = 30
