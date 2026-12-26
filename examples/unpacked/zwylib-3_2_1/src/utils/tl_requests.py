import re
import asyncio
from typing import Callable, Any

from android_utils import run_on_ui_thread
from client_utils import get_client, get_messages_controller, send_request

from java import cast
from org.telegram.tgnet import TLRPC, TLObject
from org.telegram.messenger import ChatObject

from .async_tools import safe_call, safe_set_future_result, safe_set_future_exception
from .deprecation import deprecate
from .java_utils import iterable_to_arraylist
from .logs import logger, req_logger


class RequestError(Exception):
    def __init__(self, code: int, text: str):
        super().__init__(f"Error {code}: {text}")
        self.code = code
        self.text = text
        match = FLOOD_WAIT_RE.fullmatch(text or "")
        self.flood_wait_seconds: int | None = int(match.group(1)) if match else None

    @classmethod
    def from_tl(cls, error: TLRPC.TL_error) -> "RequestError":
        return cls(int(error.code), str(error.text))


def channel_id(chat_id: int) -> int:
    return abs(chat_id)


def messages_controller(account: int | None):
    if account is None:
        return get_messages_controller()
    return get_client(account).get_messages_controller()


def process_updates(updates: TLRPC.TL_updates, account: int | None = None):
    if not isinstance(updates, TLRPC.TL_updates):
        req_logger.debug("Response is not TLRPC.TL_updates:", type(updates).__name__)
        return

    try:
        messages_controller(account).processUpdates(cast(TLRPC.Updates, updates), False)
    except Exception:
        logger.error("Failed to process updates from a response:", exc_info=True)


def request_callback_factory(callback: Callable | None, account: int | None = None):
    def inner_callback(response, error):
        process_updates(response, account)
        safe_call(callback, response, error)
    return inner_callback


class Requests:
    @classmethod
    async def async_send(
            cls,
            req: TLObject,
            delay: int | None = None,
            *,
            request_timeout: float | None = None,
            flood_wait_retries: int = 0,
            max_flood_wait: float = 60,
            account: int | None = None,
            **kwargs
    ) -> TLObject:
        attempt = 0
        while True:
            try:
                return await cls.send_once(req, delay, request_timeout, account, **kwargs)
            except RequestError as e:
                wait = e.flood_wait_seconds
                if wait is None or attempt >= flood_wait_retries or wait > max_flood_wait:
                    raise
                attempt += 1
                req_logger.debug(f"FLOOD_WAIT_{wait}, retry {attempt}/{flood_wait_retries}.")
                await asyncio.sleep(wait)
                delay = None

    @classmethod
    async def send_once(cls, req: TLObject, delay: int | None, request_timeout: float | None, account: int | None, **kwargs) -> TLObject:
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        def callback(response: TLObject, error: TLRPC.TL_error):
            if error:
                safe_set_future_exception(future, RequestError.from_tl(error))
            else:
                safe_set_future_result(future, response)

        cls.send(req, callback, delay, account=account, **kwargs)
        if request_timeout is None:
            return await future
        return await asyncio.wait_for(future, request_timeout + (delay or 0) / 1000)

    @staticmethod
    def send(req, callback: Callable | None, delay: int | None = None, *, account: int | None = None, **kwargs):
        for k, v in kwargs.items():
            setattr(req, k, v)

        def do_send():
            inner = request_callback_factory(callback, account)
            if account is None:
                send_request(req, inner)
            else:
                get_client(account).send_request(req, inner)

        req_logger.debug("Sending request", req, "with delay", delay, "account", account)
        run_on_ui_thread(do_send, delay=delay or 0)

    @staticmethod
    @deprecate("ChatAdmin.reload_admins()", name="Requests.reload_admins()")
    def reload_admins(chat_id: int):
        ChatAdmin.reload_admins(chat_id)

    @staticmethod
    def delete_messages(messages: list[int], peer_id: int, topic_id: int | None = None, *, account: int | None = None):
        run_on_ui_thread(
            lambda: messages_controller(account).deleteMessages(
                iterable_to_arraylist(messages), None, None,
                peer_id, topic_id or 0, True, 0
            )
        )
        req_logger.debug(f"Deleted {messages} in '{peer_id}' (thread id {topic_id or 0}).")

    @staticmethod
    @deprecate("ChatAdmin.change_slowmode()", name="Requests.change_slowmode()")
    async def change_slowmode(chat_id: int, seconds=0, delay=0):
        await ChatAdmin.change_slowmode(chat_id, seconds, delay)

    @staticmethod
    @deprecate("ChatAdmin.ban()", name="Requests.ban()")
    async def ban(chat_id: int, peer_id: int, until_date: int | None = None, delay=0):
        await ChatAdmin.ban(chat_id, peer_id, until_date, delay)

    @staticmethod
    @deprecate("ChatAdmin.unban()", name="Requests.unban()")
    async def unban(chat_id: int, target_peer_id: int, delay=0):
        await ChatAdmin.unban(chat_id, target_peer_id, delay)

    @classmethod
    async def get_message(cls, peer_id: int, message_id: int, *, account: int | None = None) -> TLRPC.messages_Messages | None:
        return await cls.get_messages(peer_id, [message_id], account=account)

    @staticmethod
    async def get_messages(peer_id: int, messages: list[int], *, account: int | None = None) -> TLRPC.messages_Messages | None:
        controller = messages_controller(account)
        if ChatObject.isChannel(controller.getChat(-peer_id)):
            req = TLRPC.TL_channels_getMessages()
            req.channel = controller.getInputChannel(-peer_id)
        else:
            req = TLRPC.TL_messages_getMessages()
        return await Requests.async_send(req, account=account, id=iterable_to_arraylist(messages))

    @staticmethod
    async def search_messages(peer_id: int, delay=0, *, account: int | None = None, **kwargs) -> TLRPC.messages_Messages:
        msg_controller = messages_controller(account)

        req = TLRPC.TL_messages_search()
        req.peer = msg_controller.getInputPeer(peer_id)
        req.filter = kwargs.pop("filter", TLRPC.TL_inputMessagesFilterEmpty())
        req.q = kwargs.pop("q", "")

        from_id: Any = kwargs.pop("from_id", None)
        if from_id:
            req.from_id = msg_controller.getInputPeer(from_id)

        top_msg_id: Any = kwargs.pop("top_msg_id", None)
        if top_msg_id:
            req.top_msg_id = top_msg_id
            req.flags |= 2

        saved_peer_id: Any = kwargs.pop("saved_peer_id", None)
        if saved_peer_id:
            req.saved_peer_id = msg_controller.getInputPeer(saved_peer_id)

        saved_reaction: Any = kwargs.pop("saved_reaction", None)
        if saved_reaction:
            req.saved_reaction.add(saved_reaction.toTLReaction())

        response = await Requests.async_send(req, delay, account=account, **kwargs)
        return cast(TLRPC.messages_Messages, response)

    @staticmethod
    @deprecate("ChatAdmin.get_chat_participant()", name="Requests.get_chat_participant()")
    async def get_chat_participant(chat_id: int, target_peer_id: int) -> TLRPC.TL_channels_channelParticipant:
        return await ChatAdmin.get_chat_participant(chat_id, target_peer_id)


class ChatAdmin:
    @staticmethod
    def reload_admins(chat_id: int, *, account: int | None = None):
        messages_controller(account).loadChannelAdmins(channel_id(chat_id), False)
        req_logger.debug(f"Reloaded admin list in '{chat_id}'.")

    @staticmethod
    async def change_slowmode(chat_id: int, seconds=0, delay=0, *, account: int | None = None):
        await Requests.async_send(
            TLRPC.TL_channels_toggleSlowMode(),
            delay,
            account=account,
            channel=messages_controller(account).getInputChannel(channel_id(chat_id)),
            seconds=seconds
        )

    @staticmethod
    async def ban(chat_id: int, peer_id: int, until_date: int | None = None, delay=0, *, account: int | None = None):
        banned_rights = TLRPC.TL_chatBannedRights()
        banned_rights.until_date = until_date or 0

        for attr in dir(banned_rights):
            if isinstance(getattr(banned_rights, attr), bool):
                setattr(banned_rights, attr, True)

        msg_controller = messages_controller(account)
        await Requests.async_send(
            TLRPC.TL_channels_editBanned(),
            delay,
            account=account,
            participant=msg_controller.getInputPeer(peer_id),
            channel=msg_controller.getInputChannel(channel_id(chat_id)),
            banned_rights=banned_rights
        )

    @staticmethod
    async def unban(chat_id: int, target_peer_id: int, delay=0, *, account: int | None = None):
        msg_controller = messages_controller(account)
        await Requests.async_send(
            TLRPC.TL_channels_editBanned(),
            delay,
            account=account,
            participant=msg_controller.getInputPeer(target_peer_id),
            channel=msg_controller.getInputChannel(channel_id(chat_id)),
            banned_rights=TLRPC.TL_chatBannedRights()
        )

    @staticmethod
    async def get_chat_participant(chat_id: int, target_peer_id: int, *, account: int | None = None) -> TLRPC.TL_channels_channelParticipant:
        msg_controller = messages_controller(account)
        return cast(
            TLRPC.TL_channels_channelParticipant,
            await Requests.async_send(
                TLRPC.TL_channels_getParticipant(),
                account=account,
                channel=msg_controller.getInputChannel(channel_id(chat_id)),
                participant=msg_controller.getInputPeer(target_peer_id)
            )
        )


FLOOD_WAIT_RE = re.compile(r"FLOOD_WAIT_(\d+)")
