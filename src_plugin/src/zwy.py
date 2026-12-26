"""Обновления из канала: за постом следит ZwyLib. GitHub Releases проверяет update.py."""
from . import backup
from .safe import report

# заполняет release.py: id канала @fwmPlugins и номер поста с файлом
CHANNEL_ID = 0
POST_ID = 0
PLUGIN_ID = "fwmCore"


def installed():
    return any(x.lower() == "zwylib" for x in backup.installed())


def configured():
    return CHANNEL_ID > 0 and POST_ID > 0


def fallback():
    if not (installed() and configured()):
        return False
    try:
        import zwylib
        zwylib.add_autoupdater_task(CHANNEL_ID, POST_ID, plugin_id=PLUGIN_ID)
        return True
    except Exception:
        report("zwylib update")
        return False


def release():
    """Снять задачу ZwyLib (обновления из канала выключены)."""
    if not installed():
        return
    try:
        import zwylib
        zwylib.remove_autoupdater_task(PLUGIN_ID)
    except Exception:
        report("zwylib update")
