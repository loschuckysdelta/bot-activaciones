import os
import time
import uuid
import requests
from telebot import types


# =========================================================
# CONFIGURACIÓN
# =========================================================

URL_IMAGEN = "https://i.postimg.cc/PqxzbJ4Z/image.png"

# API DE LICENCIAS
API_INFO_USER = "https://server-yape.vercel.app/api/chucky/info_user"
API_ACTIVATE_USER = "https://server-yape.vercel.app/api/chucky/activate_user"

# API DE CRÉDITOS E HISTORIAL / VENTAS
API_PANEL = "https://activaciones.vercel.app"
API_USER = f"{API_PANEL}/api/user"
API_DEDUCT_CREDITS = f"{API_PANEL}/api/deduct_credits"
API_SALES = f"{API_PANEL}/api/sales"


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
FILE_ID_CACHE = None


# =========================================================
# SESIONES TEMPORALES
# =========================================================

SESIONES = {}

HISTORIAL_SESIONES = {}
HISTORIAL_POR_PAGINA = 3
HISTORIAL_TTL_SEGUNDOS = 900  # 15 minutos


# =========================================================
# HTTP SESSION
# =========================================================

http = requests.Session()


# =========================================================
# ASEGURAR IMAGEN
# =========================================================

def asegurar_imagen():
    if not os.path.exists(CARPETA_IMAGENES):
        os.makedirs(CARPETA_IMAGENES, exist_ok=True)

    if os.path.exists(RUTA_IMAGEN):
        return

    try:
        respuesta = http.get(URL_IMAGEN, stream=True, timeout=10)
        if respuesta.status_code == 200:
            with open(RUTA_IMAGEN, "wb") as archivo:
                for chunk in respuesta.iter_content(chunk_size=1024):
                    if chunk:
                        archivo.write(chunk)
    except Exception as e:
        print(f"[ACTIVATE] Error descargando imagen: {e}")


# =========================================================
# CONSULTAR USUARIO DE LICENCIAS
# =========================================================

def consultar_usuario_yape(correo):
    try:
        respuesta = http.get(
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
        respuesta = http.get(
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
        respuesta = http.post(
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
        respuesta = http.post(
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


def consultar_historial_ventas(telegram_id=None, email=None):
    params = {}
    if email:
        params["email"] = email.strip().lower()
    if telegram_id is not None:
        params["telegramId"] = str(telegram_id)

    try:
        respuesta = http.get(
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

        if email:
            correo_buscado = email.strip().lower()
            ventas = [
                v for v in ventas
                if isinstance(v, dict) and str(v.get("email", "")).strip().lower() == correo_buscado
            ]
        elif telegram_id is not None:
            tid_buscado = str(telegram_id)
            filtradas_tid = [
                v for v in ventas
                if isinstance(v, dict) and str(v.get("telegramId", v.get("telegram_id", ""))) == tid_buscado
            ]
            if filtradas_tid:
                ventas = filtradas_tid

        return {"ok": True, "ventas": ventas}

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
        k for k, v in HISTORIAL_SESIONES.items()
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
    total = len(ventas)
    total_paginas = max(1, (total + HISTORIAL_POR_PAGINA - 1) // HISTORIAL_POR_PAGINA)
    pagina = max(0, min(pagina, total_paginas - 1))

    inicio = pagina * HISTORIAL_POR_PAGINA
    fin = inicio + HISTORIAL_POR_PAGINA
    bloque = ventas[inicio:fin]

    filtro_txt = f"\n📧 Filtro: <code>{sesion['email']}</code>" if sesion.get("email") else ""

    lineas = [
        f"[<b>#YapeXpress</b>] ➣ HISTORIAL DE ACTIVACIONES{filtro_txt}",
        f"📄 Página <b>{pagina + 1}</b> de <b>{total_paginas}</b> (Total: <b>{total}</b>)\n"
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

    lineas.append("\n👇 Selecciona una licencia de esta página:")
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
        f"- Correo ➣ <code>{correo}</code>\n\n"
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
        f"- Correo ➣ <code>{correo}</code>\n\n"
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

    asegurar_imagen()

    # =====================================================
    # /historial [correo_opcional]
    # =====================================================

    @bot.message_handler(commands=["historial"])
    def historial(message):
        _limpiar_sesiones_historial()

        partes = message.text.split(maxsplit=1)
        correo_filtro = partes[1].strip().lower() if len(partes) > 1 else None

        if correo_filtro and "@" not in correo_filtro:
            bot.reply_to(
                message,
                "⚠️ <b>USO INCORRECTO</b>\n\n"
                "Usa <code>/historial</code> para ver tus activaciones o:\n"
                "<code>/historial correo@gmail.com</code>",
                parse_mode="HTML"
            )
            return

        if correo_filtro:
            resultado = consultar_historial_ventas(email=correo_filtro)
        else:
            resultado = consultar_historial_ventas(telegram_id=message.from_user.id)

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
            destino = f"<code>{correo_filtro}</code>" if correo_filtro else "tu ID"
            bot.reply_to(
                message,
                f"📭 <b>SIN HISTORIAL</b>\n\n"
                f"No hay activaciones registradas para {destino}.",
                parse_mode="HTML"
            )
            return

        ventas_ordenadas = list(reversed(ventas))
        token = uuid.uuid4().hex[:10]

        HISTORIAL_SESIONES[token] = {
            "telegram_id": message.from_user.id,
            "email": correo_filtro,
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
        func=lambda call: call.data.startswith("hist:pag:")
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
        func=lambda call: call.data.startswith("hist:ver:")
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
        func=lambda call: call.data.startswith("hist:cerrar:")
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


    # =====================================================
    # /activate
    # =====================================================

    @bot.message_handler(commands=["activate"])
    def activate(message):
        global FILE_ID_CACHE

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
                    f"📧 <code>{correo}</code>\n\n"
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
                f"📧 <code>{correo}</code>\n\n"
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

        try:
            if FILE_ID_CACHE:
                bot.send_photo(
                    message.chat.id,
                    FILE_ID_CACHE,
                    caption=texto,
                    reply_markup=teclado,
                    parse_mode="HTML"
                )
            elif os.path.exists(RUTA_IMAGEN):
                with open(RUTA_IMAGEN, "rb") as photo:
                    msg = bot.send_photo(
                        message.chat.id,
                        photo,
                        caption=texto,
                        reply_markup=teclado,
                        parse_mode="HTML"
                    )
                    FILE_ID_CACHE = msg.photo[-1].file_id
            else:
                msg = bot.send_photo(
                    message.chat.id,
                    URL_IMAGEN,
                    caption=texto,
                    reply_markup=teclado,
                    parse_mode="HTML"
                )
                FILE_ID_CACHE = msg.photo[-1].file_id
        except Exception as e:
            print(f"[ACTIVATE] Error enviando panel: {e}")


    # =====================================================
    # BOTONES DE BANCOS Y YAPE
    # =====================================================

    @bot.callback_query_handler(
        func=lambda call: call.data.startswith("lic:yape:")
        or call.data.startswith("lic:bcp:")
        or call.data.startswith("lic:ibk:")
        or call.data.startswith("lic:bbva:")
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
        func=lambda call: call.data.startswith("lic:continuar:")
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
        func=lambda call: call.data.startswith("lic:regresar:")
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

    @bot.callback_query_handler(
        func=lambda call: call.data.startswith("lic:confirmar:")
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

        telegram_id = sesion["telegram_id"]
        username = call.from_user.username or sesion.get("username", "")
        correo = sesion["correo"]
        original = sesion["original"]
        licencias = sesion["licencias"]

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

            respuesta = http.post(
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
        func=lambda call: call.data.startswith("lic:volver:")
        or call.data.startswith("lic:salir:")
        or call.data.startswith("lic:cancelar:")
    )
    def cerrar_panel(call):
        partes = call.data.split(":")
        token = partes[2] if len(partes) == 3 else None

        bot.answer_callback_query(call.id)

        if token:
            SESIONES.pop(token, None)

        try:
            bot.delete_message(
                call.message.chat.id,
                call.message.message_id
            )
        except Exception as e:
            print(f"[ACTIVATE] Error cerrando panel: {e}")