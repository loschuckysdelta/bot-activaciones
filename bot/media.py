"""Reutiliza los identificadores de archivos estáticos aceptados por Telegram."""
from threading import Lock
from weakref import WeakKeyDictionary

from telebot.apihelper import ApiTelegramException
from telebot.types import InputMediaPhoto


_cache = WeakKeyDictionary()
_lock = Lock()
_INVALID_ID = (
    "wrong file identifier",
    "invalid file id",
    "file reference expired",
    "file_reference_expired",
    "file_id_invalid",
)


class _Entry:
    def __init__(self):
        self.lock = Lock()
        self.file_id = None


def cached_media(bot, key, operation, original=None, kind="photo"):
    with _lock:
        entries = _cache.setdefault(bot, {})
        entry = entries.get(key)
        if entry is None:
            entry = entries[key] = _Entry()

    def use_file_id():
        file_id = entry.file_id
        if file_id:
            try:
                return operation(file_id)
            except ApiTelegramException as error:
                if error.error_code != 400 or not any(
                    detail in error.description.lower() for detail in _INVALID_ID
                ):
                    raise
                with _lock:
                    if entry.file_id == file_id:
                        entry.file_id = None
        return None

    if entry.file_id:
        message = use_file_id()
        if message is not None:
            return message

    with entry.lock:
        message = use_file_id()
        if message is not None:
            return message
        message = original() if original is not None else operation(key)
        file = getattr(message, kind, None)
        if kind == "photo" and file:
            file = file[-1]
        if file:
            with _lock:
                entry.file_id = file.file_id
        return message


def send_photo(bot, chat_id, photo, **kwargs):
    return cached_media(bot, photo, lambda source: bot.send_photo(chat_id, source, **kwargs))


def edit_photo(bot, photo, *, caption, parse_mode, **kwargs):
    return cached_media(
        bot,
        photo,
        lambda source: bot.edit_message_media(
            media=InputMediaPhoto(source, caption=caption, parse_mode=parse_mode),
            **kwargs,
        ),
    )
