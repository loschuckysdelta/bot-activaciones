from bot.media import send_photo, edit_photo

import html
import os
from threading import Lock
import requests

from bot.http_client import session as http_session
from telebot import types


# =========================================================
# CONFIGURACIÓN
# =========================================================

API_CREAR_TOKEN = "https://server-yape.vercel.app/api/xpress/create_token"
API_DESCONTAR = "https://activaciones.vercel.app/api/deduct_credits"

API_KEY = os.environ.get("YAPE_API_KEY", "")

IMAGEN_MENU = "https://i.postimg.cc/3J2jGDLD/image.png"

# Precio de cada token
COSTOS_TOKEN = {
    7: 2,
    15: 5,
    30: 7
}

# Selección temporal de cada usuario
SELECCION_TOKEN = {}

# Evita dobles clics simultáneos por usuario
GENERANDO_TOKEN = set()
BLOQUEO_GENERANDO_TOKEN = Lock()


def editar_mensaje(bot, call, caption, reply_markup=None):
    try:
        if call.message.content_type == "photo":
            bot.edit_message_caption(
                caption=caption,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
        else:
            bot.edit_message_text(
                text=caption,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
    except Exception:
        pass


# =========================================================
# TEXTO DEL MENÚ
# =========================================================

def texto_menu(obj, dias):

    usuario = obj.from_user

    username = (
        f"@{usuario.username}"
        if usuario.username
        else usuario.first_name or "Sin username"
    )

    costo = COSTOS_TOKEN.get(dias, 0)

    return (
        "🎟 <b>[#YapeXCenter_bot] • GENERADOR DE TOKENS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Usuario:</b> {html.escape(username)}\n"
        f"🆔 <b>ID:</b> <code>{usuario.id}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⏳ <b>Duración elegida:</b> {dias} días\n"
        f"💳 <b>Costo del token:</b> {costo} créditos\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "<i>Elige una duración y pulsa Generar Token.</i>"
    )


# =========================================================
# BOTONERA PRINCIPAL
# =========================================================

def teclado_token(user_id):

    dias = SELECCION_TOKEN.get(user_id, 7)

    teclado = types.InlineKeyboardMarkup()

    btn7 = types.InlineKeyboardButton(
        f"✅ 7d ({COSTOS_TOKEN[7]} cr)" if dias == 7 else f"7d ({COSTOS_TOKEN[7]} cr)",
        callback_data="token_dias_7"
    )

    btn15 = types.InlineKeyboardButton(
        f"✅ 15d ({COSTOS_TOKEN[15]} cr)" if dias == 15 else f"15d ({COSTOS_TOKEN[15]} cr)",
        callback_data="token_dias_15"
    )

    btn30 = types.InlineKeyboardButton(
        f"✅ 30d ({COSTOS_TOKEN[30]} cr)" if dias == 30 else f"30d ({COSTOS_TOKEN[30]} cr)",
        callback_data="token_dias_30"
    )

    generar = types.InlineKeyboardButton(
        f"⚡ GENERAR ({COSTOS_TOKEN.get(dias, 2)} CRÉDITOS)",
        callback_data="token_generar"
    )

    cancelar = types.InlineKeyboardButton(
        "❌ CERRAR",
        callback_data="token_cancelar"
    )

    teclado.row(btn7, btn15, btn30)
    teclado.row(generar)
    teclado.row(cancelar)

    return teclado


# =========================================================
# BOTONERA TOKEN GENERADO
# =========================================================

def teclado_final():

    teclado = types.InlineKeyboardMarkup()

    teclado.row(
        types.InlineKeyboardButton(
            "🔄 GENERAR OTRO",
            callback_data="token_volver"
        ),
        types.InlineKeyboardButton(
            "❌ CERRAR",
            callback_data="token_cancelar"
        )
    )

    return teclado


# =========================================================
# REGISTRAR COMANDOS
# =========================================================

def registrar_token_yape(bot):

    # =====================================================
    # /token
    # =====================================================

    @bot.message_handler(commands=["token"])
    def comando_token(message):

        user_id = message.from_user.id

        SELECCION_TOKEN[user_id] = 7

        send_photo(
            bot,
            message.chat.id,
            photo=IMAGEN_MENU,
            caption=texto_menu(message, 7),
            reply_markup=teclado_token(user_id),
            parse_mode="HTML"
        )

    # =====================================================
    # FUNCIÓN CAMBIAR DÍAS
    # =====================================================

    def cambiar_dias(call, dias):

        user_id = call.from_user.id

        if user_id in GENERANDO_TOKEN:
            bot.answer_callback_query(call.id, "⏳ Espera a que termine...")
            return

        SELECCION_TOKEN[user_id] = dias

        bot.answer_callback_query(call.id, f"✅ {dias} días seleccionados")

        editar_mensaje(
            bot,
            call,
            texto_menu(call, dias),
            reply_markup=teclado_token(user_id)
        )

    # =====================================================
    # 7 DÍAS
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_dias_7"
    )
    def seleccionar_7(call):
        cambiar_dias(call, 7)

    # =====================================================
    # 15 DÍAS
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_dias_15"
    )
    def seleccionar_15(call):
        cambiar_dias(call, 15)

    # =====================================================
    # 30 DÍAS
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_dias_30"
    )
    def seleccionar_30(call):
        cambiar_dias(call, 30)

    # =====================================================
    # GENERAR TOKEN
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_generar"
    )
    def generar_token(call):

        user_id = call.from_user.id

        with BLOQUEO_GENERANDO_TOKEN:
            en_proceso = user_id in GENERANDO_TOKEN
            if not en_proceso:
                GENERANDO_TOKEN.add(user_id)
        if en_proceso:
            bot.answer_callback_query(
                call.id,
                "⏳ Ya se está procesando tu token...",
                show_alert=False
            )
            return

        try:
            dias = SELECCION_TOKEN.get(user_id, 7)
            costo = COSTOS_TOKEN[dias]

            bot.answer_callback_query(
                call.id,
                "⏳ Generando token..."
            )

            editar_mensaje(
                bot,
                call,
                "⏳ <b>Procesando solicitud...</b>\n"
                f"Generando token de <b>{dias} días</b> y verificando créditos."
            )

            # =================================================
            # PASO 1: GENERAR TOKEN
            # =================================================

            try:

                respuesta_token = http_session().post(
                    API_CREAR_TOKEN,
                    headers={
                        "x-api-key": API_KEY,
                        "Content-Type": "application/json"
                    },
                    json={
                        "days": dias
                    },
                    timeout=20
                )

            except requests.exceptions.RequestException as error:

                editar_mensaje(
                    bot,
                    call,
                    "❌ <b>No se pudo conectar con la API de tokens.</b>\n\n"
                    f"<code>{html.escape(str(error))}</code>",
                    reply_markup=teclado_final()
                )

                return

            # =================================================
            # COMPROBAR RESPUESTA
            # =================================================

            if not respuesta_token.ok:

                editar_mensaje(
                    bot,
                    call,
                    "❌ <b>ERROR AL GENERAR TOKEN</b>\n\n"
                    f"📡 Código ➣ <code>{respuesta_token.status_code}</code>\n\n"
                    f"<code>{html.escape(respuesta_token.text[:1500])}</code>",
                    reply_markup=teclado_final()
                )

                return

            try:
                data = respuesta_token.json()
            except ValueError:

                editar_mensaje(
                    bot,
                    call,
                    "❌ <b>La API de tokens no devolvió JSON válido.</b>",
                    reply_markup=teclado_final()
                )

                return

            # =================================================
            # BUSCAR TOKEN
            # =================================================

            token = (
                data.get("token")
                or data.get("key")
                or data.get("license")
                or data.get("licenseKey")
            )

            # Buscar dentro de data
            if not token and isinstance(data.get("data"), dict):

                token = (
                    data["data"].get("token")
                    or data["data"].get("key")
                    or data["data"].get("license")
                    or data["data"].get("licenseKey")
                )

            if not token:

                editar_mensaje(
                    bot,
                    call,
                    "❌ <b>La API respondió pero no encontré el token.</b>\n\n"
                    f"<code>{html.escape(str(data)[:1500])}</code>",
                    reply_markup=teclado_final()
                )

                return

            # =================================================
            # PASO 2: DESCONTAR CRÉDITOS
            # =================================================

            try:

                respuesta_creditos = http_session().post(
                    API_DESCONTAR,
                    json={
                        "telegramId": str(user_id),
                        "amount": costo
                    },
                    timeout=15
                )

            except requests.exceptions.RequestException as error:

                editar_mensaje(
                    bot,
                    call,
                    "⚠️ <b>EL TOKEN FUE GENERADO</b>\n\n"
                    "Pero ocurrió un error al conectar con "
                    "la API de créditos.\n\n"
                    f"<code>{html.escape(str(error))}</code>",
                    reply_markup=teclado_final()
                )

                return

            # =================================================
            # ERROR AL DESCONTAR
            # =================================================

            if not respuesta_creditos.ok:

                try:

                    error_data = respuesta_creditos.json()

                    mensaje_error = (
                        error_data.get("message")
                        or error_data.get("error")
                        or respuesta_creditos.text
                    )

                except ValueError:

                    mensaje_error = respuesta_creditos.text

                editar_mensaje(
                    bot,
                    call,
                    "❌ <b>NO SE PUDIERON DESCONTAR LOS CRÉDITOS</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"⏳ <b>Duración:</b> {dias} días\n"
                    f"💳 <b>Costo:</b> {costo} créditos\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📝 <b>Detalle:</b> {html.escape(str(mensaje_error))}\n\n"
                    "💡 Para recargar créditos usa /buy",
                    reply_markup=teclado_final()
                )

                return

            # =================================================
            # TOKEN + CRÉDITOS OK
            # =================================================

            token_seguro = html.escape(str(token))

            texto_final = (
                "✨ <b>[#YapeXCenter_bot] • TOKEN GENERADO</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏳ <b>Duración:</b> {dias} días\n"
                f"💳 <b>Créditos descontados:</b> {costo}\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "🔑 <b>Tu token (toca para copiar):</b>\n"
                f"<blockquote><code>{token_seguro}</code></blockquote>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "📲 <b>¿Cómo activarlo?</b>\n"
                "1. Toca el ícono de la personita 👤\n"
                "2. Entra en <b>Configuración</b>\n"
                "3. Abre <b>Autocompletado</b>\n"
                "4. Pega el token y confirma\n\n"
                "⚠️ <i>Un solo uso • Sin fecha de caducidad de canje.</i>"
            )

            editar_mensaje(
                bot,
                call,
                texto_final,
                reply_markup=teclado_final()
            )
        finally:
            with BLOQUEO_GENERANDO_TOKEN:
                GENERANDO_TOKEN.discard(user_id)

    # =====================================================
    # GENERAR OTRO
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_volver"
    )
    def token_volver(call):

        user_id = call.from_user.id

        if user_id in GENERANDO_TOKEN:
            bot.answer_callback_query(call.id, "⏳ Espera a que termine...")
            return

        SELECCION_TOKEN[user_id] = 7

        bot.answer_callback_query(call.id)

        try:
            if call.message.content_type == "photo":
                edit_photo(
                    bot,
                    IMAGEN_MENU,
                    caption=texto_menu(call, 7),
                    parse_mode="HTML",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    reply_markup=teclado_token(user_id)
                )
            else:
                bot.edit_message_text(
                    texto_menu(call, 7),
                    call.message.chat.id,
                    call.message.message_id,
                    reply_markup=teclado_token(user_id),
                    parse_mode="HTML"
                )
        except Exception:
            pass

    # =====================================================
    # CANCELAR
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data == "token_cancelar"
    )
    def cancelar(call):

        user_id = call.from_user.id
        SELECCION_TOKEN.pop(user_id, None)

        bot.answer_callback_query(
            call.id,
            "❌ Cerrado"
        )

        try:

            bot.delete_message(
                call.message.chat.id,
                call.message.message_id
            )

        except Exception:
            pass
