import time
import uuid
import requests

from bot.http_client import session as http_session
from telebot import types


# =========================================================
# CONFIGURACIÓN
# =========================================================

API_PANEL = "https://activaciones.vercel.app"
API_SALES = f"{API_PANEL}/api/sales"

HISTORIAL_SESIONES = {}
HISTORIAL_POR_PAGINA = 3
HISTORIAL_TTL_SEGUNDOS = 900  # 15 minutos



# =========================================================
# HISTORIAL / VENTAS (POST Y GET /api/sales)
# =========================================================

def registrar_venta_historial(telegram_id, username, email, products, credits_used, credits_remaining):
    payload = {
        "telegramId": str(telegram_id),
        "username": username or "",
        "email": (email or "").strip().lower(),
        "products": list(products) if products else [],
        "creditsUsed": int(credits_used),
        "creditsRemaining": int(credits_remaining)
    }

    try:
        respuesta = http_session().post(
            API_SALES,
            json=payload,
            timeout=10
        )

        if respuesta.ok:
            print(f"[HISTORIAL] Venta guardada en /api/sales: {payload}")
            return True

        print(f"[HISTORIAL] Falló POST /api/sales status={respuesta.status_code} resp={respuesta.text}")
    except requests.RequestException as e:
        print(f"[HISTORIAL] Error de red en POST /api/sales: {e}")

    return False


def consultar_historial_ventas(telegram_id):
    tid_buscado = str(telegram_id).strip()
    params = {"telegramId": tid_buscado}

    try:
        respuesta = http_session().get(
            API_SALES,
            params=params,
            timeout=10
        )

        if respuesta.status_code == 404:
            return {"ok": True, "ventas": []}

        respuesta.raise_for_status()
        datos = respuesta.json()

        if isinstance(datos, list):
            ventas = datos
        elif isinstance(datos, dict):
            ventas = datos.get("sales", datos.get("historial", datos.get("data", [])))
            if not isinstance(ventas, list):
                ventas = []
        else:
            ventas = []

        # Filtro estricto: solo activaciones que coincidan exactamente con su ID
        ventas_del_usuario = [
            v for v in ventas
            if isinstance(v, dict) and str(v.get("telegramId", v.get("telegram_id", ""))).strip() == tid_buscado
        ]

        return {"ok": True, "ventas": ventas_del_usuario}

    except requests.RequestException as e:
        print(f"[HISTORIAL] Error consultando /api/sales: {e}")
        return {"ok": False, "tipo": "conexion"}
    except ValueError:
        return {"ok": False, "tipo": "json"}


# =========================================================
# HELPERS HISTORIAL PAGINADO (3 EN 3)
# =========================================================

def _limpiar_sesiones_historial():
    ahora = time.time()
    expiradas = [
        k for k, v in HISTORIAL_SESIONES.copy().items()
        if ahora - v.get("ts", 0) > HISTORIAL_TTL_SEGUNDOS
    ]
    for k in expiradas:
        HISTORIAL_SESIONES.pop(k, None)


def _extraer_productos_item(item):
    productos = item.get("products", [])
    if isinstance(productos, list):
        return [str(p) for p in productos if p]
    if productos:
        return [str(productos)]
    return []


def _formatear_etiqueta_boton(item, indice_global):
    correo = str(item.get("email", "sin correo")).strip()
    productos = _extraer_productos_item(item)
    prod_txt = "/".join(productos) if productos else "LICENCIA"
    return f"{indice_global + 1}. {prod_txt} • {correo[:18]}"


def _generar_texto_historial_pagina(sesion, pagina):
    ventas = sesion["ventas"]
    tid = sesion["telegram_id"]
    total = len(ventas)
    total_paginas = max(1, (total + HISTORIAL_POR_PAGINA - 1) // HISTORIAL_POR_PAGINA)
    pagina = max(0, min(pagina, total_paginas - 1))

    inicio = pagina * HISTORIAL_POR_PAGINA
    fin = inicio + HISTORIAL_POR_PAGINA
    bloque = ventas[inicio:fin]

    lineas = [
        f"[<b>#YapeXpress</b>] ➣ HISTORIAL DE ACTIVACIONES\n"
        f"🆔 ID: <code>{tid}</code>",
        f"📄 Página <b>{pagina + 1}</b> de <b>{total_paginas}</b> (Total: <b>{total}</b>)"
    ]

    for offset, item in enumerate(bloque):
        idx = inicio + offset + 1
        email_item = item.get("email", "—")
        productos = _extraer_productos_item(item)
        productos_str = ", ".join(productos) if productos else "—"
        usados = item.get("creditsUsed", item.get("credits_used", 0))
        restantes = item.get("creditsRemaining", item.get("credits_remaining", 0))
        fecha = item.get("createdAt", item.get("date", item.get("fecha", "")))
        fecha_str = f"\n🕒 <code>{fecha}</code>" if fecha else ""

        lineas.append(
            f"<b>{idx}.</b> 📧 <code>{email_item}</code>\n"
            f"🔐 Licencias: <b>{productos_str}</b>\n"
            f"💰 Usados: <b>{usados}</b> | Restantes: <b>{restantes}</b>"
            f"{fecha_str}"
        )

    lineas.append("👇 Selecciona una licencia de esta página:")
    return "\n\n".join(lineas)


def _generar_teclado_historial_pagina(token, sesion, pagina):
    ventas = sesion["ventas"]
    total = len(ventas)
    total_paginas = max(1, (total + HISTORIAL_POR_PAGINA - 1) // HISTORIAL_POR_PAGINA)
    pagina = max(0, min(pagina, total_paginas - 1))

    inicio = pagina * HISTORIAL_POR_PAGINA
    fin = inicio + HISTORIAL_POR_PAGINA
    bloque = ventas[inicio:fin]

    teclado = types.InlineKeyboardMarkup()

    for offset, item in enumerate(bloque):
        idx_global = inicio + offset
        teclado.row(
            types.InlineKeyboardButton(
                _formatear_etiqueta_boton(item, idx_global),
                callback_data=f"hist:ver:{token}:{pagina}:{idx_global}"
            )
        )

    nav = []
    if pagina > 0:
        nav.append(
            types.InlineKeyboardButton(
                "⬅️ Retroceder",
                callback_data=f"hist:pag:{token}:{pagina - 1}"
            )
        )
    if pagina < total_paginas - 1:
        nav.append(
            types.InlineKeyboardButton(
                "Avanzar ➡️",
                callback_data=f"hist:pag:{token}:{pagina + 1}"
            )
        )
    if nav:
        teclado.row(*nav)

    teclado.row(
        types.InlineKeyboardButton(
            "↩️ Regresar / Cerrar",
            callback_data=f"hist:cerrar:{token}"
        )
    )

    return teclado


def _generar_texto_detalle_activacion(item, idx_global):
    email_item = item.get("email", "—")
    tid_item = item.get("telegramId", item.get("telegram_id", "—"))
    user_item = item.get("username", "")
    user_txt = f"\n👤 Usuario: @{user_item}" if user_item else ""
    productos = _extraer_productos_item(item)
    productos_str = ", ".join(productos) if productos else "—"
    usados = item.get("creditsUsed", item.get("credits_used", 0))
    restantes = item.get("creditsRemaining", item.get("credits_remaining", 0))
    fecha = item.get("createdAt", item.get("date", item.get("fecha", "")))
    fecha_str = f"\n🕒 Fecha: <code>{fecha}</code>" if fecha else ""

    return (
        f"[<b>#YapeXpress</b>] ➣ DETALLE #{idx_global + 1}\n\n"
        f"📧 Correo: <code>{email_item}</code>\n"
        f"🆔 ID: <code>{tid_item}</code>{user_txt}\n"
        f"🔐 Licencias activadas: <b>{productos_str}</b>\n"
        f"💰 Créditos usados: <b>{usados}</b>\n"
        f"💳 Créditos restantes: <b>{restantes}</b>"
        f"{fecha_str}"
    )


def _generar_teclado_detalle_activacion(token, pagina):
    teclado = types.InlineKeyboardMarkup()
    teclado.row(
        types.InlineKeyboardButton(
            "⬅️ Regresar a la lista",
            callback_data=f"hist:pag:{token}:{pagina}"
        )
    )
    teclado.row(
        types.InlineKeyboardButton(
            "❌ Cerrar",
            callback_data=f"hist:cerrar:{token}"
        )
    )
    return teclado


# =========================================================
# REGISTRAR HANDLERS
# =========================================================

def registrar_historial(bot):

    # =====================================================
    # /historial
    # Extrae el ID del usuario y envía todo lo activado con ese ID
    # =====================================================

    @bot.message_handler(commands=["historial"])
    def historial(message):
        _limpiar_sesiones_historial()

        telegram_id = message.from_user.id
        resultado = consultar_historial_ventas(telegram_id=telegram_id)

        if not resultado["ok"]:
            bot.reply_to(
                message,
                "⚠️ <b>ERROR DEL SERVIDOR</b>\n\n"
                "No pude consultar el historial en este momento.",
                parse_mode="HTML"
            )
            return

        ventas = resultado["ventas"]
        if not ventas:
            bot.reply_to(
                message,
                f"📭 <b>SIN HISTORIAL</b>\n\n"
                f"No hay activaciones registradas para tu ID <code>{telegram_id}</code>.",
                parse_mode="HTML"
            )
            return

        ventas_ordenadas = list(reversed(ventas))
        token = uuid.uuid4().hex[:10]

        HISTORIAL_SESIONES[token] = {
            "telegram_id": telegram_id,
            "ventas": ventas_ordenadas,
            "ts": time.time()
        }

        pagina = 0
        texto = _generar_texto_historial_pagina(HISTORIAL_SESIONES[token], pagina)
        teclado = _generar_teclado_historial_pagina(token, HISTORIAL_SESIONES[token], pagina)

        bot.reply_to(
            message,
            texto,
            reply_markup=teclado,
            parse_mode="HTML"
        )

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("hist:pag:")
    )
    def historial_paginar(call):
        _limpiar_sesiones_historial()
        partes = call.data.split(":")
        if len(partes) != 4:
            bot.answer_callback_query(call.id)
            return

        _, _, token, pag_str = partes
        sesion = HISTORIAL_SESIONES.get(token)
        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Este historial expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        try:
            pagina = int(pag_str)
        except ValueError:
            pagina = 0

        sesion["ts"] = time.time()
        texto = _generar_texto_historial_pagina(sesion, pagina)
        teclado = _generar_teclado_historial_pagina(token, sesion, pagina)

        bot.answer_callback_query(call.id)
        try:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=texto,
                reply_markup=teclado,
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[HISTORIAL] Error paginando: {e}")

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("hist:ver:")
    )
    def historial_ver_detalle(call):
        _limpiar_sesiones_historial()
        partes = call.data.split(":")
        if len(partes) != 5:
            bot.answer_callback_query(call.id)
            return

        _, _, token, pag_str, idx_str = partes
        sesion = HISTORIAL_SESIONES.get(token)
        if not sesion:
            bot.answer_callback_query(call.id, "⚠️ Este historial expiró.", show_alert=True)
            return

        if call.from_user.id != sesion["telegram_id"]:
            bot.answer_callback_query(call.id, "❌ Este menú no te pertenece.", show_alert=True)
            return

        try:
            pagina = int(pag_str)
            idx_global = int(idx_str)
        except ValueError:
            bot.answer_callback_query(call.id, "⚠️ Registro inválido.", show_alert=True)
            return

        ventas = sesion["ventas"]
        if idx_global < 0 or idx_global >= len(ventas):
            bot.answer_callback_query(call.id, "⚠️ Registro no encontrado.", show_alert=True)
            return

        sesion["ts"] = time.time()
        texto = _generar_texto_detalle_activacion(ventas[idx_global], idx_global)
        teclado = _generar_teclado_detalle_activacion(token, pagina)

        bot.answer_callback_query(call.id)
        try:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=texto,
                reply_markup=teclado,
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"[HISTORIAL] Error mostrando detalle: {e}")

    @bot.callback_query_handler(
        func=lambda call: (call.data or "").startswith("hist:cerrar:")
    )
    def historial_cerrar(call):
        partes = call.data.split(":")
        token = partes[2] if len(partes) == 3 else None

        bot.answer_callback_query(call.id)
        if token:
            HISTORIAL_SESIONES.pop(token, None)

        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception as e:
            print(f"[HISTORIAL] Error cerrando historial: {e}")
