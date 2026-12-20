import html
import os
from threading import Lock
import uuid
import requests

from bot.http_client import session as http_session
from telebot import types

from bot.media import cached_media
from bot.historial import registrar_venta_historial


# =========================================================
# CONFIGURACIÓN
# =========================================================

URL_IMAGEN = "https://i.postimg.cc/PqxzbJ4Z/image.png"

# API DE LICENCIAS
API_INFO_USER = "https://server-yape.vercel.app/api/chucky/info_user"
API_ACTIVATE_USER = "https://server-yape.vercel.app/api/chucky/activate_user"

# API DE CRÉDITOS
API_PANEL = "https://activaciones.vercel.app"
API_USER = f"{API_PANEL}/api/user"
API_DEDUCT_CREDITS = f"{API_PANEL}/api/deduct_credits"


# =========================================================
# PRECIOS
# =========================================================

PRECIO_YAPE = 25
PRECIO_BCP = 7
PRECIO_IBK = 7
PRECIO_BBVA = 7


# =========================================================
# IMAGEN
# =========================================================

CARPETA_IMAGENES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets", "imagenes"
)
NOMBRE_ARCHIVO = "logo_activacion.png"
RUTA_IMAGEN = os.path.join(CARPETA_IMAGENES, NOMBRE_ARCHIVO)


# =========================================================
# SESIONES TEMPORALES
# =========================================================

SESIONES = {}


# =========================================================
# HTTP SESSION
# =========================================================



# =========================================================
# ASEGURAR IMAGEN
# =========================================================

def asegurar_imagen():
    if os.path.exists(RUTA_IMAGEN):
        return

    try:
        os.makedirs(CARPETA_IMAGENES, exist_ok=True)
        with http_session().get(URL_IMAGEN, stream=True, timeout=10) as respuesta:
            respuesta.raise_for_status()
            temporal = RUTA_IMAGEN + ".tmp"
            with open(temporal, "wb") as archivo:
                for chunk in respuesta.iter_content(chunk_size=65536):
                    archivo.write(chunk)
            if os.path.getsize(temporal):
                os.replace(temporal, RUTA_IMAGEN)
    except (OSError, requests.RequestException) as e:
        print(f"[ACTIVATE] Error descargando imagen: {e}")


# =========================================================
# CONSULTAR USUARIO DE LICENCIAS
# =========================================================

def consultar_usuario_yape(correo):
    try:
        respuesta = http_session().get(
            API_INFO_USER,
            params={"email": correo},
            timeout=10
        )

        if respuesta.status_code == 404:
            return {"ok": False, "tipo": "no_encontrado"}

        respuesta.raise_for_status()
        datos = respuesta.json()
        return {"ok": True, "datos": datos}

    except requests.RequestException as e:
        print(f"[ACTIVATE] Error info_user: {e}")
        return {"ok": False, "tipo": "conexion"}
    except ValueError:
        return {"ok": False, "tipo": "json"}


# =========================================================
# CONVERTIR DATOS A LICENCIAS
# =========================================================

def obtener_licencias(datos):
    return {
        "yape": bool(datos.get("payment", False)),
        "bcp": bool(datos.get("bcp", False)),
        "ibk": bool(datos.get("ibk", False)),
        "bbva": bool(datos.get("bbva", False))
    }


# =========================================================
# CONSULTAR CRÉDITOS TELEGRAM
# =========================================================

def consultar_creditos(telegram_id):
    try:
        respuesta = http_session().get(
            API_USER,
            params={"id": str(telegram_id)},
            timeout=10
        )

        if respuesta.status_code == 404:
            return {"ok": False, "tipo": "no_registrado"}

        respuesta.raise_for_status()
        datos = respuesta.json()
        usuario = datos.get("user", datos.get("usuario", datos))
        creditos = usuario.get("credits", usuario.get("creditos", 0))

        try:
            creditos = int(creditos)
        except (TypeError, ValueError):
            creditos = 0

        return {
            "ok": True,
            "creditos": creditos,
            "datos": usuario
        }

    except requests.RequestException as e:
        print(f"[CREDITOS] Error consultando usuario: {e}")
        return {"ok": False, "tipo": "conexion"}
    except ValueError:
        return {"ok": False, "tipo": "json"}


# =========================================================
# DESCONTAR CRÉDITOS
# =========================================================

def descontar_creditos(telegram_id, cantidad):
    payload = {
        "telegramId": str(telegram_id),
        "amount": abs(cantidad)
    }

    try:
        respuesta = http_session().post(
            API_DEDUCT_CREDITS,
            json=payload,
            timeout=10
        )

        if respuesta.ok:
            print(f"[CREDITOS] Éxito al descontar con payload: {payload}")
            return True

        print(f"[CREDITOS] Falló status={respuesta.status_code} respuesta={respuesta.text}")
    except requests.RequestException as e:
        print(f"[CREDITOS] Error de red en {API_DEDUCT_CREDITS}: {e}")

    return False


# =========================================================
# CALCULAR PRECIO (SOLO COBRA LICENCIAS NUEVAS)
# =========================================================

def calcular_precio(original, nuevas):
    total = 0

    if not original["yape"] and nuevas["yape"]:
        total += PRECIO_YAPE

    if not original["bcp"] and nuevas["bcp"]:
        total += PRECIO_BCP

    if not original["ibk"] and nuevas["ibk"]:
        total += PRECIO_IBK

    if not original["bbva"] and nuevas["bbva"]:
        total += PRECIO_BBVA

    return total


# =========================================================
# OBTENER LICENCIAS NUEVAS SELECCIONADAS
# =========================================================

def obtener_nuevas_seleccionadas(original, licencias):
    etiquetas = {
        "yape": "YAPE",
        "bcp": "BCP",
        "ibk": "INTERBANK",
        "bbva": "BBVA"
    }
    return [
        etiquetas[clave]
        for clave in ("yape", "bcp", "ibk", "bbva")
        if not original.get(clave, False) and licencias.get(clave, False)
    ]


# =========================================================
# GENERAR TEXTO PANEL PRINCIPAL
# =========================================================

def generar_texto(correo, licencias, precio=0, creditos=0):
    yape = "✅" if licencias["yape"] else "⬜"
    bcp = "✅" if licencias["bcp"] else "⬜"
    ibk = "✅" if licencias["ibk"] else "⬜"
    bbva = "✅" if licencias["bbva"] else "⬜"

    return (
        f"[<b>#YapeXpress</b>] ➣ ACTIVAR LICENCIAS\n\n"
        f"[📧] <b>CLIENTE</b>\n"
        f"- Correo ➣ <code>{html.escape(correo)}</code>\n\n"
        f"[👨‍💼] <b>TU ESTADO</b>\n"
        f"- Sistema ➣ ACTIVO\n"
        f"- Créditos ➣ <b>{creditos} disponibles</b>\n\n"
        f"[🔐] <b>LICENCIAS DISPONIBLES</b>\n"
        f"{yape} <b>YAPE</b> ➣ {PRECIO_YAPE} créditos\n"
        f"{bcp} <b>BCP</b> ➣ {PRECIO_BCP} créditos\n"
        f"{ibk} <b>INTERBANK</b> ➣ {PRECIO_IBK} créditos\n"
        f"{bbva} <b>BBVA</b> ➣ {PRECIO_BBVA} créditos\n\n"
        f"[💰] <b>COSTO</b>\n"
        f"- Total ➣ <b>{precio} créditos</b>"
    )


# =========================================================
# GENERAR TEXTO CONFIRMACIÓN
# =========================================================

def generar_texto_confirmacion(correo, productos, precio):
    productos_str = ", ".join(productos) if productos else "NINGUNO"

    return (
        f"[<b>#YapeXpress</b>] ➣ CONFIRMAR ACTIVACIÓN\n\n"
        f"[📧] <b>CLIENTE</b>\n"
        f"- Correo ➣ <code>{html.escape(correo)}</code>\n\n"
        f"[🔐] <b>LICENCIAS</b>\n"
        f"- Productos ➣ <b>{productos_str}</b>\n\n"
        f"[💰] <b>COSTO</b>\n"
        f"- Créditos ➣ <b>{precio} créditos</b>"
    )


# =========================================================
# GENERAR TECLADO PANEL PRINCIPAL
# =========================================================

def generar_teclado(token, licencias, original):
    teclado = types.InlineKeyboardMarkup()

    if not original["yape"]:
        txt_yape = "✅ YAPE" if licencias["yape"] else "⬜ YAPE"
        teclado.row(
            types.InlineKeyboardButton(
                txt_yape,
                callback_data=f"lic:yape:{token}"
            )
        )

    botones_bancos = []
    if not original["bcp"]:
        txt_bcp = "✅ BCP" if licencias["bcp"] else "⬜ BCP"
        botones_bancos.append(
            types.InlineKeyboardButton(txt_bcp, callback_data=f"lic:bcp:{token}")
        )

    if not original["ibk"]:
        txt_ibk = "✅ IBK" if licencias["ibk"] else "⬜ IBK"
        botones_bancos.append(
            types.InlineKeyboardButton(txt_ibk, callback_data=f"lic:ibk:{token}")
        )

    if not original["bbva"]:
        txt_bbva = "✅ BBVA" if licencias["bbva"] else "⬜ BBVA"
        botones_bancos.append(
            types.InlineKeyboardButton(txt_bbva, callback_data=f"lic:bbva:{token}")
        )

    if botones_bancos:
        teclado.row(*botones_bancos)

    if not all(original.values()):
        teclado.row(
            types.InlineKeyboardButton(
                "➡ CONTINUAR",
                callback_data=f"lic:continuar:{token}"
            )
        )

    teclado.row(
        types.InlineKeyboardButton(
            "❌ CANCELAR",
            callback_data=f"lic:cancelar:{token}"
        )
    )

    return teclado


# =========================================================
# GENERAR TECLADO CONFIRMACIÓN
# =========================================================

def generar_teclado_confirmacion(token):
    teclado = types.InlineKeyboardMarkup()

    teclado.row(
        types.InlineKeyboardButton(
            "✅ CONFIRMAR",
            callback_data=f"lic:confirmar:{token}"
        ),
        types.InlineKeyboardButton(
            "❌ CANCELAR",
            callback_data=f"lic:cancelar:{token}"
        )
    )

    teclado.row(
        types.InlineKeyboardButton(
            "⬅️ REGRESAR",
            callback_data=f"lic:regresar:{token}"
        )
    )

    return teclado


# =========================================================
# REGISTRAR HANDLERS
# =========================================================

def registrar_activate(bot):

    # =====================================================
    # /activate
    # =====================================================

    @bot.message_handler(commands=["activate"])
    def activate(message):
        args = message.text.split(maxsplit=1)

        if len(args) < 2:
            bot.reply_to(
                message,
                "⚠️ <b>USO INCORRECTO</b>\n\n"
                "Ingresa el correo:\n\n"
                "<code>/activate correo@gmail.com</code>",
                parse_mode="HTML"
            )
            return

        correo = args[1].strip().lower()
        resultado_creditos = consultar_creditos(message.from_user.id)

        if not resultado_creditos["ok"]:
            if resultado_creditos["tipo"] == "no_registrado":
                bot.reply_to(
                    message,
                    "❌ <b>NO ESTÁS REGISTRADO</b>\n\n"
                    "No se encontró tu cuenta en el sistema.",
                    parse_mode="HTML"
                )
                return

            bot.reply_to(
                message,
                "⚠️ <b>ERROR DE CRÉDITOS</b>\n\n"
                "No pude consultar tu saldo.",
                parse_mode="HTML"
            )
            return

        creditos = resultado_creditos["creditos"]
        consulta = consultar_usuario_yape(correo)

        if not consulta["ok"]:
            if consulta["tipo"] == "no_encontrado":
                bot.reply_to(
                    message,
                    "❌ <b>CORREO NO ENCONTRADO</b>\n\n"
                    f"📧 <code>{html.escape(correo)}</code>\n\n"
                    "El correo no existe en el sistema.",
                    parse_mode="HTML"
                )
                return

            bot.reply_to(
                message,
                "⚠️ <b>ERROR DEL SERVIDOR</b>\n\n"
                "No pude consultar las licencias.",
                parse_mode="HTML"
            )
            return

        datos = consulta["datos"]

        if datos.get("banned", False):
            bot.reply_to(
                message,
                "🚫 <b>USUARIO BLOQUEADO</b>\n\n"
                f"📧 <code>{html.escape(correo)}</code>\n\n"
                "No se pueden realizar activaciones.",
                parse_mode="HTML"
            )
            return

        licencias = obtener_licencias(datos)
        token = uuid.uuid4().hex[:10]

        SESIONES[token] = {
            "correo": correo,
            "telegram_id": message.from_user.id,
            "username": message.from_user.username or "",
            "creditos": creditos,
            "licencias": licencias.copy(),
            "original": licencias.copy()
        }

        precio = calcular_precio(
            SESIONES[token]["original"],
            SESIONES[token]["licencias"]
        )

        texto = generar_texto(correo, licencias, precio, creditos)
        teclado = generar_teclado(token, licencias, SESIONES[token]["original"])

        def enviar(photo):
            return bot.send_photo(
                message.chat.id, photo, caption=texto, reply_markup=teclado, parse_mode="HTML"
            )

        def enviar_original():
            asegurar_imagen()
            if os.path.exists(RUTA_IMAGEN):
                with open(RUTA_IMAGEN, "rb") as photo:
                    return enviar(photo)
            return enviar(URL_IMAGEN)

        try:
            cached_media(bot, URL_IMAGEN, enviar, original=enviar_original)
        except Exception as e:
            print(f"[ACTIVATE] Error enviando panel: {e}")


    # =====================================================
    # BOTONES DE BANCOS Y YAPE
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("lic:yape:")
        or (call.data or "").startswith("lic:bcp:")
        or (call.data or "").startswith("lic:ibk:")
        or (call.data or "").startswith("lic:bbva:")
    )
    def toggle_banco(call):
        partes = call.data.split(":")

        if len(partes) != 3:
            bot.answer_callback_query(call.id, "❌ Botón inválido.")
            return

        banco = partes[1]
        token = partes[2]
        sesion = SESIONES.get(token)

        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Esta operación expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        licencias = sesion["licencias"]
        original = sesion["original"]

        if original.get(banco, False):
            bot.answer_callback_query(call.id, "✅ Esta licencia ya está comprada.", show_alert=True)
            return

        licencias[banco] = not licencias[banco]
        precio = calcular_precio(original, licencias)

        bot.answer_callback_query(call.id)

        try:
            bot.edit_message_caption(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                caption=generar_texto(
                    sesion["correo"],
                    licencias,
                    precio,
                    sesion["creditos"]
                ),
                reply_markup=generar_teclado(token, licencias, original),
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[ACTIVATE] Error editando panel: {e}")


    # =====================================================
    # CONTINUAR -> PANTALLA DE CONFIRMACIÓN
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("lic:continuar:")
    )
    def continuar(call):
        partes = call.data.split(":")

        if len(partes) != 3:
            bot.answer_callback_query(call.id)
            return

        token = partes[2]
        sesion = SESIONES.get(token)

        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Esta operación expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        original = sesion["original"]
        licencias = sesion["licencias"]
        productos = obtener_nuevas_seleccionadas(original, licencias)
        precio = calcular_precio(original, licencias)

        if not productos or precio <= 0:
            bot.answer_callback_query(
                call.id,
                "⚠️ Selecciona al menos una licencia nueva.",
                show_alert=True
            )
            return

        bot.answer_callback_query(call.id, "Continuando...")

        try:
            bot.edit_message_caption(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                caption=generar_texto_confirmacion(
                    sesion["correo"],
                    productos,
                    precio
                ),
                reply_markup=generar_teclado_confirmacion(token),
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[ACTIVATE] Error abriendo confirmación: {e}")


    # =====================================================
    # REGRESAR -> VOLVER AL PANEL DE SELECCIÓN
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("lic:regresar:")
    )
    def regresar(call):
        partes = call.data.split(":")

        if len(partes) != 3:
            bot.answer_callback_query(call.id)
            return

        token = partes[2]
        sesion = SESIONES.get(token)

        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Esta operación expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        original = sesion["original"]
        licencias = sesion["licencias"]
        precio = calcular_precio(original, licencias)

        bot.answer_callback_query(call.id)

        try:
            bot.edit_message_caption(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                caption=generar_texto(
                    sesion["correo"],
                    licencias,
                    precio,
                    sesion["creditos"]
                ),
                reply_markup=generar_teclado(token, licencias, original),
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[ACTIVATE] Error regresando al panel: {e}")


    # =====================================================
    # CONFIRMAR -> ACTIVAR, DESCONTAR CRÉDITOS Y GUARDAR HISTORIAL
    # =====================================================

    bloqueo_confirmaciones = Lock()
    confirmaciones = set()

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("lic:confirmar:")
    )
    def confirmar(call):
        partes = call.data.split(":")

        if len(partes) != 3:
            bot.answer_callback_query(call.id)
            return

        token = partes[2]
        sesion = SESIONES.get(token)

        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Esta operación expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        claves = {("usuario", sesion["telegram_id"]), ("correo", sesion["correo"])}
        with bloqueo_confirmaciones:
            ocupado = not claves.isdisjoint(confirmaciones)
            if not ocupado:
                confirmaciones.update(claves)
        if ocupado:
            bot.answer_callback_query(call.id)
            return
        try:
            procesar_confirmacion(call, sesion, token)
        finally:
            with bloqueo_confirmaciones:
                confirmaciones.difference_update(claves)

    def procesar_confirmacion(call, sesion, token):
        telegram_id = sesion["telegram_id"]
        username = call.from_user.username or sesion.get("username", "")
        correo = sesion["correo"]
        original = sesion["original"]
        licencias = sesion["licencias"].copy()

        consulta_previa = consultar_usuario_yape(correo)

        if not consulta_previa["ok"]:
            bot.answer_callback_query(
                call.id,
                "⚠️ No pude verificar el estado actual de las licencias.",
                show_alert=True
            )
            return

        original_actual = obtener_licencias(consulta_previa["datos"])

        seleccion_final = {
            "yape": original_actual["yape"] or licencias["yape"],
            "bcp": original_actual["bcp"] or licencias["bcp"],
            "ibk": original_actual["ibk"] or licencias["ibk"],
            "bbva": original_actual["bbva"] or licencias["bbva"],
        }

        precio = calcular_precio(original_actual, seleccion_final)

        if precio <= 0:
            bot.answer_callback_query(
                call.id,
                "⚠️ Selecciona al menos una licencia nueva.",
                show_alert=True
            )
            return

        resultado_creditos = consultar_creditos(telegram_id)

        if not resultado_creditos["ok"]:
            bot.answer_callback_query(
                call.id,
                "⚠️ No pude consultar tus créditos.",
                show_alert=True
            )
            return

        creditos = resultado_creditos["creditos"]

        if creditos < precio:
            faltan = precio - creditos
            bot.answer_callback_query(call.id, "❌ Créditos insuficientes.", show_alert=True)
            bot.send_message(
                call.message.chat.id,
                (
                    "❌ <b>CRÉDITOS INSUFICIENTES</b>\n\n"
                    f"💰 Tienes ➣ <b>{creditos} créditos</b>\n"
                    f"💳 Necesitas ➣ <b>{precio} créditos</b>\n"
                    f"📉 Te faltan ➣ <b>{faltan} créditos</b>\n\n"
                    "🛒 ¿Quieres comprar créditos?\n\n"
                    "Escribe:\n<code>/buy</code>"
                ),
                parse_mode="HTML"
            )
            return

        # =================================================
        # ACTIVAR EN API
        # =================================================

        try:
            payload = {
                "payment": True,
                "yape": seleccion_final["yape"],
                "bcp": seleccion_final["bcp"],
                "ibk": seleccion_final["ibk"],
                "bbva": seleccion_final["bbva"]
            }

            respuesta = http_session().post(
                API_ACTIVATE_USER,
                params={"email": correo},
                json=payload,
                timeout=10
            )

            if respuesta.status_code == 404:
                bot.answer_callback_query(call.id, "❌ Usuario no encontrado.", show_alert=True)
                return

            respuesta.raise_for_status()

        except requests.RequestException as e:
            print(f"[ACTIVATE] Error activate_user: {e}")
            bot.answer_callback_query(call.id, "⚠️ Error activando la licencia.", show_alert=True)
            return

        # =================================================
        # VERIFICAR QUE LA API REALMENTE GUARDÓ LA COMPRA
        # =================================================

        consulta_actualizada = consultar_usuario_yape(correo)

        if not consulta_actualizada["ok"]:
            bot.answer_callback_query(
                call.id,
                "⚠️ Se activó la solicitud, pero no pude verificarla. No se descontaron créditos.",
                show_alert=True
            )
            return

        nuevas_reales = obtener_licencias(consulta_actualizada["datos"])

        nuevas_seleccionadas = {
            banco: (seleccion_final[banco] and not original[banco])
            for banco in ("yape", "bcp", "ibk", "bbva")
        }

        no_guardadas = [
            banco.upper()
            for banco, es_nueva in nuevas_seleccionadas.items()
            if es_nueva and not nuevas_reales.get(banco, False)
        ]

        if no_guardadas:
            bot.answer_callback_query(
                call.id,
                "⚠️ La API no confirmó: " + ", ".join(no_guardadas) + ". No se descontaron créditos.",
                show_alert=True
            )
            return

        productos_activados = obtener_nuevas_seleccionadas(original_actual, nuevas_reales)

        # =================================================
        # DESCONTAR CRÉDITOS SOLO DESPUÉS DE CONFIRMAR
        # =================================================

        descuento_ok = descontar_creditos(telegram_id, precio)

        if not descuento_ok:
            bot.answer_callback_query(
                call.id,
                "⚠️ La licencia quedó activa, pero falló el descuento de créditos.",
                show_alert=True
            )
            return

        nuevos_creditos = creditos - precio

        # =================================================
        # GUARDAR EN HISTORIAL (/api/sales)
        # =================================================

        registrar_venta_historial(
            telegram_id=telegram_id,
            username=username,
            email=correo,
            products=productos_activados,
            credits_used=precio,
            credits_remaining=nuevos_creditos
        )

        sesion["creditos"] = nuevos_creditos
        sesion["original"] = nuevas_reales.copy()
        sesion["licencias"] = nuevas_reales.copy()

        try:
            teclado_post = generar_teclado(token, nuevas_reales, nuevas_reales)

            bot.edit_message_caption(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                caption=generar_texto(
                    correo,
                    nuevas_reales,
                    0,
                    nuevos_creditos
                ),
                reply_markup=teclado_post,
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[ACTIVATE] Error actualizando resultado: {e}")

        bot.answer_callback_query(
            call.id,
            "✅ Activación completada.",
            show_alert=True
        )


    # =====================================================
    # VOLVER / SALIR / CANCELAR
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("lic:volver:")
        or (call.data or "").startswith("lic:salir:")
        or (call.data or "").startswith("lic:cancelar:")
    )
    def cerrar_panel(call):
        partes = call.data.split(":")
        token = partes[2] if len(partes) == 3 else None

        bot.answer_callback_query(call.id)

        if token:
            sesion = SESIONES.get(token)
            if sesion and call.from_user.id != sesion["telegram_id"]:
                return
            SESIONES.pop(token, None)

        try:
            bot.delete_message(
                call.message.chat.id,
                call.message.message_id
            )
        except Exception as e:
            print(f"[ACTIVATE] Error cerrando panel: {e}")
