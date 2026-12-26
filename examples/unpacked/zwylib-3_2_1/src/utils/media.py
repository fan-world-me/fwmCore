import asyncio
from asyncio import Future
from typing import Any

from android_utils import run_on_ui_thread
from client_utils import get_file_loader, get_notification_center, NotificationCenterDelegate

from org.telegram.tgnet import TLRPC
from org.telegram.messenger import FileLoader, MessageObject, NotificationCenter, ImageLocation

from .async_tools import safe_set_future_result
from .constants import FILE_LOADER_PRIORITY_NORMAL
from .logs import logger


async def ensure_media_downloaded(msg_obj: MessageObject) -> bool:
    media: TLRPC.MessageMedia | None = MessageObject.getMedia(msg_obj)
    if not media:
        logger.debug("Media not found in MessageObject:", msg_obj)
        return False

    file_loader = get_file_loader()
    attachment = media.photo or media.document
    file_name = FileLoader.getAttachFileName(attachment)
    file_path = file_loader.getPathToAttach(attachment, True)

    if is_downloaded(file_path):
        logger.debug("Media already exists:", file_path.getAbsolutePath())
        return True

    logger.debug("Starting download of", file_name)

    future = asyncio.get_running_loop().create_future()
    observer = MediaDownloadObserver(file_name, future)
    nc = get_notification_center()

    def start_download():
        nc.addObserver(observer.delegate, NotificationCenter.fileLoaded)
        nc.addObserver(observer.delegate, NotificationCenter.fileLoadFailed)

        if is_downloaded(file_path):
            safe_set_future_result(future, True)
            return

        if msg_obj.isPhoto():
            location = ImageLocation.getForPhoto(
                FileLoader.getClosestPhotoSizeWithSize(media.photo.sizes, MAX_PHOTO_SIDE),
                media.photo
            )
            file_loader.loadFile(location, "image", "jpg", FILE_LOADER_PRIORITY_NORMAL, CACHE_TYPE)
        else:
            file_loader.loadFile(media.document, None, FILE_LOADER_PRIORITY_NORMAL, CACHE_TYPE)

    def stop_download():
        nc.removeObserver(observer.delegate, NotificationCenter.fileLoaded)
        nc.removeObserver(observer.delegate, NotificationCenter.fileLoadFailed)

    run_on_ui_thread(start_download)
    try:
        return await asyncio.wait_for(future, timeout=DOWNLOAD_TIMEOUT_S)
    except asyncio.TimeoutError:
        logger.warning(f"Download of '{file_name}' did not finish in {DOWNLOAD_TIMEOUT_S} seconds.")
        return False
    except Exception:
        logger.error(f"Exception during download of '{file_name}':", exc_info=True)
        return False
    finally:
        run_on_ui_thread(stop_download)


def is_downloaded(file_path) -> bool:
    return bool(file_path and file_path.exists() and file_path.length() > 0)


class MediaDownloadObserver:
    def __init__(self, target_file_name: str, future: Future):
        self.target_file_name = target_file_name
        self.future = future
        self.delegate = NotificationCenterDelegate()
        self.delegate.didReceivedNotification = self.notification_received

    # noinspection PyUnusedLocal
    def notification_received(self, notification_id: int, account: int, args: list[Any]):
        if not args or not args[0]:
            return

        file_name = str(args[0])
        if file_name != self.target_file_name:
            return

        if self.future.done():
            return

        if notification_id == NotificationCenter.fileLoaded:
            logger.debug("File downloaded:", self.target_file_name)
            safe_set_future_result(self.future, True)
        elif notification_id == NotificationCenter.fileLoadFailed:
            logger.debug("File download failed:", self.target_file_name)
            safe_set_future_result(self.future, False)


MAX_PHOTO_SIDE = 9999
CACHE_TYPE = 1
DOWNLOAD_TIMEOUT_S = 600
