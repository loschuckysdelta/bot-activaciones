import io
import urllib.request

from bot.media import cached_media
from telebot.apihelper import ApiTelegramException
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto


def registrar_buy(bot):

    # URLs de las imágenes del carrusel (1/3, 2/3, 3/3)
    IMG_SLIDE_1 = "https://i.postimg.cc/XJvyJMSk/image.png"   # Yape App (1/3)
    IMG_SLIDE_2 = "https://i.postimg.cc/zBDGjTxv/image.png"   # Plan Vouchers (2/3)
    IMG_SLIDE_3 = "https://i.postimg.cc/XNmsyWNX/image.png"   # Compra de Créditos (3/3)

    # URLs de compra
    URL_COMPRAR_APP = "https://t.me/tuchuckynet_x?text=Hola%2C%20quiero%20comprar%20la%20Aplicaci%C3%B3n%20Yape%20App"
    URL_COMPRAR_VOUCHERS = "https://t.me/tuchuckynet_x?text=Hola%2C%20quiero%20adquirir%20el%20Plan%20de%20Vouchers%20(30%20d%C3%ADas%20por%20S%2F%205)"
    URL_COMPRAR_CREDITOS = "https://t.me/tuchuckynet_x?text=Hola%2C%20quiero%20comprar%20cr%C3%A9ditos%20(m%C3%ADnimo%2050%20cr%C3%A9ditos%20-%20S%2F%2050)"

    SLIDES = [
        {
            "key": "slide_1",
            "url": IMG_SLIDE_1,
            "buy_text": "🚀 Comprar Aplicación",
            "buy_url": URL_COMPRAR_APP,
            "caption": (
                "🚀 <b>Yape App · 1/3</b>\n\n"
                "Aplicación para Android y iPhone. Realiza Yapeos, transferencias, "
                "recargas y mucho más. Es de pago único y acceso permanente.\n\n"
                "➢ Descarga Android → /apk\n"
                "➢ Descarga iPhone → /iphone"
            ),
        },
        {
            "key": "slide_2",
            "url": IMG_SLIDE_2,
            "buy_text": "⭐ Adquirir plan vouchers",
            "buy_url": URL_COMPRAR_VOUCHERS,
            "caption": (
                "⭐ <b>Plan Vouchers · 2/3</b>\n\n"
                "Genera todos los vouchers que necesites, cuando quieras. Más de "
                "15 formatos disponibles.\n\n"
                "➢ Uso ilimitado.\n"
                "➢ Operativo 24/7.\n"
                "➢ Formatos disponibles → /ejemplos\n\n"
                "<i>Plan activo: 30 días — S/ 5</i>"
            ),
        },
        {
            "key": "slide_3",
            "url": IMG_SLIDE_3,
            "buy_text": "💰 Comprar créditos",
            "buy_url": URL_COMPRAR_CREDITOS,
            "caption": (
                "💰 <b>Compra de Créditos · 3/3</b>\n\n"
                "Bot exclusivo para clientes que tienen su cuenta de Yape Fake en "
                "aplicativo. Te permite activar a mitad de precio para que puedas "
                "ganar el 50% 💸.\n\n"
                "➢ Costo por activación 25 créditos.\n"
                "➢ Recarga mínima 50 créditos.\n"
                "➢ Tutorial de uso → /tutorial"
            ),
        },
    ]

    total_slides = len(SLIDES)

    # Caché de file_id de Telegram para evitar re-subir imágenes

    def descargar_imagen_bytes(url):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
        bio = io.BytesIO(data)
        bio.name = "slide.png"
        return bio

    def obtener_foto(indice):
        return descargar_imagen_bytes(SLIDES[indice]["url"])

    def guardar_foto(indice, enviar):
        def enviar_original():
            with obtener_foto(indice) as foto:
                return enviar(foto)

        return cached_media(bot, SLIDES[indice]["url"], enviar, original=enviar_original)

    def construir_teclado(indice):
        prev_idx = (indice - 1) % total_slides
        next_idx = (indice + 1) % total_slides
        slide = SLIDES[indice]

        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton(text="⬅️ Atrás", callback_data=f"buy_slide:{prev_idx}"),
            InlineKeyboardButton(text="Siguiente ➡️", callback_data=f"buy_slide:{next_idx}"),
        )
        markup.add(
            InlineKeyboardButton(text=slide["buy_text"], url=slide["buy_url"])
        )
        return markup

    @bot.message_handler(commands=["buy", "comprar", "precios"])
    def cmd_buy(message):
        indice = 0
        slide = SLIDES[indice]
        teclado = construir_teclado(indice)
        try:
            guardar_foto(
                indice,
                lambda foto: bot.send_photo(
                    message.chat.id,
                    photo=foto,
                    caption=slide["caption"],
                    parse_mode="HTML",
                    reply_markup=teclado,
                ),
            )
        except Exception as error:
            print(f"[BUY] No se pudo enviar la foto: {error}")
            if isinstance(error, ApiTelegramException) and error.error_code == 429:
                return
            bot.send_message(
                message.chat.id,
                slide["caption"],
                parse_mode="HTML",
                reply_markup=teclado,
            )

    @bot.callback_query_handler(func=lambda call: bool(call.data) and call.data.startswith("buy_slide:"))
    def callback_buy_slide(call):
        bot.answer_callback_query(call.id)

        try:
            indice = int(call.data.split(":", 1)[1])
        except (IndexError, ValueError):
            return

        if indice < 0 or indice >= total_slides:
            return

        slide = SLIDES[indice]
        teclado = construir_teclado(indice)
        chat_id = call.message.chat.id
        message_id = call.message.message_id
        contenido = getattr(call.message, "content_type", "photo")

        try:
            if contenido == "text":
                bot.edit_message_text(
                    slide["caption"],
                    chat_id,
                    message_id,
                    parse_mode="HTML",
                    reply_markup=teclado,
                )
            else:
                guardar_foto(
                    indice,
                    lambda foto: bot.edit_message_media(
                        chat_id=chat_id,
                        message_id=message_id,
                        media=InputMediaPhoto(foto, caption=slide["caption"], parse_mode="HTML"),
                        reply_markup=teclado,
                    ),
                )
        except Exception as error:
            print(f"[BUY] No se pudo cambiar la diapositiva: {error}")
            if isinstance(error, ApiTelegramException) and error.error_code == 429:
                return
            try:
                if contenido == "text":
                    bot.send_message(
                        chat_id,
                        slide["caption"],
                        parse_mode="HTML",
                        reply_markup=teclado,
                    )
                else:
                    bot.edit_message_caption(
                        chat_id=chat_id,
                        message_id=message_id,
                        caption=slide["caption"],
                        parse_mode="HTML",
                        reply_markup=teclado,
                    )
            except Exception as error_respaldo:
                print(f"[BUY] Error en respaldo: {error_respaldo}")