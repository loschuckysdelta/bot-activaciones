from bot.media import cached_media, send_photo

import base64
import html
import io
import json
import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bot.http_client import session as http_session
from PIL import Image, ImageDraw, ImageFont
from telebot import types
from telebot.apihelper import ApiTelegramException

# ========================================================
# 1. CONFIGURACIÓN DE API Y TOKENS
# ========================================================

URL_VOUCHERS = "https://chucky-vouchers.vercel.app/api"
URL_ACTIVACIONES = "https://activaciones.vercel.app/api"
X_TOKEN = (os.environ.get("ACTIVACIONES_X_TOKEN", "").strip() or '4d5a7b9c1e2f3a4b5c6d7e8f9a0b1c2d')

ADMIN_IDS = [8635600472]
LINK_ADMIN = "https://t.me/tuchuckynet_x"
LINK_DESCARGA = "https://ypfk-plus.vercel.app/"
URL_IMAGEN_PROMO = "https://i.postimg.cc/15tzKhC1/image.png"
TEXTO_MARCA_AGUA = "loschuckys.com • VERSIÓN GRATIS"

# ========================================================
# 2. ARCHIVOS, CARPETA DE VOUCHERS Y CACHÉ
# ========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_GRUPOS = os.path.join(BASE_DIR, "grupos_autorizados.json")
ARCHIVO_USOS_DIARIOS = os.path.join(BASE_DIR, "usos_diarios.json")
CARPETA_VOUCHERS_EJEMPLOS = os.path.join(BASE_DIR, "vouchers_ejemplos")

BLOQUEO_USOS = threading.RLock()
BLOQUEO_VOUCHERS = threading.RLock()
COOLDOWN_GRUPOS = {}
COOLDOWN_PRIVADO = {}
USOS_USUARIOS_DIARIOS = {}
RESET_DB_CONFIRMACIONES = {}
EJEMPLOS_CACHE = {}
AUTOGENERACION_INICIADA = False

# ========================================================
# 3. SERVICIOS Y CLASIFICACIÓN
# ========================================================

SERVICIOS_CON_GRATIS = ["yape"]
SERVICIOS_SOLO_CON_DIAS = [
    "plin", "bim", "sip", "agora", "lemon", "panda",
    "prexpe", "bcp", "ibk", "bbva", "scotiabank",
    "ripley", "falabella", "caja"
]

NOMBRES_SERVICIOS = {
    "yape": "Yape",
    "plin": "Plin",
    "bim": "Bim",
    "sip": "Sip",
    "agora": "Agora",
    "lemon": "Lemon",
    "panda": "Panda",
    "prexpe": "Prexpe",
    "bcp": "BCP",
    "ibk": "Interbank",
    "bbva": "BBVA",
    "scotiabank": "Scotiabank",
    "ripley": "Ripley",
    "falabella": "Falabella",
    "caja": "Caja"
}

BLOQUEOS_EJEMPLOS = {comando: threading.Lock() for comando in NOMBRES_SERVICIOS}


# ========================================================
# FUNCIONES AUXILIARES DE PERSISTENCIA, MARCA DE AGUA Y FORMATO
# ========================================================

def cargar_grupos():
    if not os.path.isfile(ARCHIVO_GRUPOS):
        return {}
    try:
        with open(ARCHIVO_GRUPOS, encoding="utf-8") as archivo:
            datos = json.load(archivo)
        resultado = {}
        if not isinstance(datos, dict):
            return {}
        for grupo, info in datos.items():
            if not isinstance(info, dict):
                continue
            try:
                resultado[int(grupo)] = info
            except (TypeError, ValueError):
                continue
        return resultado
    except (OSError, ValueError, TypeError) as exc:
        print(f"Error leyendo grupos: {exc}")
        return {}


GRUPOS_AUTORIZADOS = cargar_grupos()


def guardar_grupos():
    try:
        temporal = ARCHIVO_GRUPOS + ".tmp"
        with open(temporal, "w", encoding="utf-8") as archivo:
            json.dump(GRUPOS_AUTORIZADOS, archivo, indent=2, ensure_ascii=False)
        os.replace(temporal, ARCHIVO_GRUPOS)
    except OSError as exc:
        print(f"Error guardando grupos: {exc}")


def convertir_antispam(valor):
    valor = str(valor).strip().lower()
    multiplicador = 60 if valor.endswith("m") else 1
    if valor.endswith(("m", "s")):
        valor = valor[:-1]
    segundos = int(valor) * multiplicador
    if segundos < 0:
        raise ValueError("El AntiSpam no puede ser negativo")
    return segundos


def texto_antispam(segundos):
    if segundos >= 60:
        mins = segundos // 60
        secs = segundos % 60
        return f"{mins}m {secs}s" if secs else f"{mins}m"
    return f"{segundos}s"


def _ahora_peru():
    try:
        return datetime.now(ZoneInfo("America/Lima"))
    except Exception:
        return datetime.now()


def _fecha_peru():
    return _ahora_peru().strftime("%Y-%m-%d")


def _leer_usos():
    try:
        with open(ARCHIVO_USOS_DIARIOS, "r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
        return datos if isinstance(datos, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        print(f"⚠️ No se pudieron leer los usos diarios: {error}")
        return {}


def _guardar_usos(datos):
    temporal = ARCHIVO_USOS_DIARIOS + ".tmp"
    with open(temporal, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2)
    os.replace(temporal, ARCHIVO_USOS_DIARIOS)


def _cargar_fuente_marca(tamaño):
    rutas_fuentes = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
        "C:\\Windows\\Fonts\\arial.ttf",
    ]
    for ruta in rutas_fuentes:
        if os.path.isfile(ruta):
            try:
                return ImageFont.truetype(ruta, tamaño)
            except Exception:
                continue
    return ImageFont.load_default()


def aplicar_marca_de_agua(imagen_bytes, texto=TEXTO_MARCA_AGUA):
    """Aplica una marca de agua diagonal semitransparente a la imagen."""
    try:
        base = Image.open(io.BytesIO(imagen_bytes)).convert("RGBA")
        ancho, alto = base.size

        capa_marca = Image.new("RGBA", (ancho, alto), (255, 255, 255, 0))
        tamaño_fuente = max(18, int(min(ancho, alto) * 0.055))
        fuente = _cargar_fuente_marca(tamaño_fuente)

        draw_temp = ImageDraw.Draw(capa_marca)
        bbox = draw_temp.textbbox((0, 0), texto, font=fuente)
        texto_w = bbox[2] - bbox[0]
        texto_h = bbox[3] - bbox[1]

        diag = int((ancho ** 2 + alto ** 2) ** 0.5)
        patron = Image.new("RGBA", (diag, diag), (255, 255, 255, 0))
        draw = ImageDraw.Draw(patron)

        paso_x = texto_w + max(60, int(ancho * 0.12))
        paso_y = texto_h + max(80, int(alto * 0.14))

        for y in range(0, diag, paso_y):
            for x in range(0, diag, paso_x):
                draw.text((x, y), texto, font=fuente, fill=(255, 0, 0, 85))

        rotada = patron.rotate(30, expand=False)
        offset_x = (rotada.width - ancho) // 2
        offset_y = (rotada.height - alto) // 2
        recorte = rotada.crop((offset_x, offset_y, offset_x + ancho, offset_y + alto))

        resultado = Image.alpha_composite(base, recorte).convert("RGB")
        salida = io.BytesIO()
        resultado.save(salida, format="PNG")
        return salida.getvalue()
    except Exception as exc:
        print(f"⚠️ No se pudo aplicar marca de agua: {exc}")
        return imagen_bytes


# ========================================================
# 4. CONSULTAR DÍAS DEL USUARIO
# ========================================================

def consultar_dias_api(user_id):
    headers = {"X-TOKEN": X_TOKEN} if X_TOKEN else {}
    url = f"{URL_ACTIVACIONES}/user?id={user_id}"

    try:
        response = http_session().get(url, headers=headers, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get("success") is True and "user" in data:
                user = data["user"]
                dias_restantes = int(user.get("days", 0) or 0)
                if dias_restantes > 0:
                    return True, dias_restantes
                return False, 0
        else:
            print(f"⚠️ Error consultando usuario: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"Error consultando días API: {e}")

    return False, 0


# ========================================================
# 5. EVALUAR PERMISO (GRUPOS PUENTE Y PRIVADO)
# ========================================================

def evaluar_permiso(chat_id, user_id, comando):
    """
    Retorna: (permitido: bool, mensaje: str, motivo: str, con_marca_agua: bool)
    """
    ahora = time.time()
    hoy_dt = _ahora_peru()

    # 1. Grupo Puente Autorizado (VIP)
    if chat_id < 0 and chat_id in GRUPOS_AUTORIZADOS:
        grupo_info = GRUPOS_AUTORIZADOS[chat_id]

        fecha_exp_str = grupo_info.get("fecha_expiracion")
        if fecha_exp_str:
            fecha_exp = datetime.strptime(fecha_exp_str, "%Y-%m-%d")
            if hoy_dt.tzinfo is not None:
                fecha_exp = fecha_exp.replace(tzinfo=hoy_dt.tzinfo)

            if hoy_dt > fecha_exp:
                return False, (
                    "⚠️ <b>¡La licencia de este Grupo Puente ha expirado!</b>\n\n"
                    "❌ El tiempo de alquiler o activación del grupo ha concluido y el bot ha suspendido el servicio.\n\n"
                    "📱 <b>¿Deseas renovar el Grupo Puente?</b>\n"
                    "✅ Contacta inmediatamente con el administrador para adquirir una nueva licencia."
                ), "grupo_expirado", False

        anti_spam = int(grupo_info.get("anti_spam", 5))
        cooldown = COOLDOWN_GRUPOS.setdefault(chat_id, {})

        transcurrido = ahora - cooldown.get(user_id, 0)
        if transcurrido < anti_spam:
            espera = max(1, int(anti_spam - transcurrido + 0.999))
            return False, f"⏳ Espera <b>{texto_antispam(espera)}</b> antes de volver a usar un comando.", "antispam", False

        cooldown[user_id] = ahora

        return True, (
            "👥 <b>Grupo Puente Autorizado (VIP)</b>\n"
            "♾️ Todos los comandos desbloqueados (Ilimitado)"
        ), "ok", False

    # 2. Privado o grupo NO autorizado: aplicar antispam
    anti_spam = 5
    transcurrido = ahora - COOLDOWN_PRIVADO.get(user_id, 0)
    if transcurrido < anti_spam:
        espera = max(1, int(anti_spam - transcurrido + 0.999))
        return False, f"⏳ Espera <b>{texto_antispam(espera)}</b> antes de usar otro comando.", "antispam", False
    COOLDOWN_PRIVADO[user_id] = ahora

    tiene_dias, cantidad_dias = consultar_dias_api(user_id)

    # Si tiene días activos -> ilimitado y SIN marca de agua
    if tiene_dias:
        return True, (
            "🌟 <b>Plan activo</b>\n"
            f"📅 Días restantes: <b>{cantidad_dias}</b>\n"
            f"♾️ Acceso concedido a /{comando}"
        ), "ok", False

    # 3. Sin días activos: servicios exclusivos de pago
    if comando in SERVICIOS_SOLO_CON_DIAS:
        return False, (
            "⚠️ <b>¡Acceso restringido!</b>\n\n"
            f"El servicio <b>/{comando}</b> requiere que tengas <b>días activos</b> en tu perfil.\n\n"
            "📱 <b>¿Deseas adquirir días o la APP completa?</b>\n"
            "✅ Contacta al administrador."
        ), "requiere_dias", False

    # 4. Sin días activos: servicio con consulta gratis diaria
    if comando in SERVICIOS_CON_GRATIS:
        with BLOQUEO_USOS:
            hoy_str = hoy_dt.strftime("%Y-%m-%d")
            datos = _leer_usos()
            datos = {k: v for k, v in datos.items() if isinstance(v, dict) and v.get("fecha") == hoy_str}
            clave = str(user_id)
            usados = int(datos.get(clave, {}).get("usos", 0))

            # 2da consulta o más -> PERMITIR pero CON marca de agua + mensaje de límite agotado abajo
            if usados >= 1:
                return True, (
                    "⚠️ <b>¡Tu consulta gratis diaria ya se agotó!</b>\n\n"
                    f"👤 Tu ID: <code>{user_id}</code>\n"
                    "📊 Restantes hoy: <b>0/1</b>\n"
                    "🖼️ Este comprobante se envió <b>con marca de agua</b>.\n\n"
                    "📱 <b>Compra días para obtener uso ilimitado y sin marca de agua.</b>"
                ), "limite_agotado_watermark", True

            # 1ra consulta gratis -> SIN marca de agua
            datos[clave] = {"fecha": hoy_str, "usos": usados + 1}
            try:
                _guardar_usos(datos)
            except OSError as error:
                print(f"❌ No se pudo guardar el contador diario: {error}")
                return False, "⚠️ No se pudo registrar tu consulta. Intenta nuevamente.", "error", False

        return True, (
            "🎁 <b>Consulta gratuita diaria (SIN marca de agua)</b>\n"
            f"📊 Uso diario: <b>1/1</b>\n"
            "🔎 Restantes hoy: <b>0</b>"
        ), "ok", False

    return False, "❌ Comando no reconocido.", "error", False


# ========================================================
# 6. CARPETA LOCAL DE VOUCHERS Y GENERACIÓN AUTOMÁTICA
# ========================================================

def _buscar_archivo_guardado(comando):
    os.makedirs(CARPETA_VOUCHERS_EJEMPLOS, exist_ok=True)
    for ext in ("jpg", "jpeg", "png", "webp"):
        ruta = os.path.join(CARPETA_VOUCHERS_EJEMPLOS, f"{comando}.{ext}")
        if os.path.isfile(ruta) and os.path.getsize(ruta) > 0:
            return ruta
    return None


def _ruta_guardado_por_defecto(comando):
    os.makedirs(CARPETA_VOUCHERS_EJEMPLOS, exist_ok=True)
    return os.path.join(CARPETA_VOUCHERS_EJEMPLOS, f"{comando}.jpg")


def solicitar_voucher_api(endpoint, payload):
    url = f"{URL_VOUCHERS}{endpoint}"
    headers = {
        "X-TOKEN": X_TOKEN,
        "Content-Type": "application/json"
    }

    try:
        response = http_session().post(url, json=payload, headers=headers, timeout=20)
        if response.status_code == 200:
            data = response.json()
            if data.get("status") and "base64" in data:
                b64_string = data["base64"]
                if "," in b64_string:
                    b64_string = b64_string.split(",")[1]
                return base64.b64decode(b64_string), None

            print(f"⚠️ Respuesta inválida en {endpoint}: {data}")
            return None, "Verifica que los datos estén bien escritos e inténtalo de nuevo."
        else:
            print(f"⚠️ Error {response.status_code} en {endpoint}: {response.text}")
            return None, "Verifica que los datos estén bien escritos e inténtalo de nuevo."
    except Exception as e:
        print(f"⚠️ Error de conexión en {endpoint}: {e}")
        return None, "No se pudo generar el comprobante en este momento. Inténtalo más tarde."


def obtener_voucher_ejemplo(comando, user_id=0):
    with BLOQUEOS_EJEMPLOS[comando]:
        if comando in EJEMPLOS_CACHE:
            return EJEMPLOS_CACHE[comando], None, False

        ruta_existente = _buscar_archivo_guardado(comando)
        if ruta_existente:
            try:
                with open(ruta_existente, "rb") as f:
                    imagen_bytes = f.read()
                if imagen_bytes:
                    nombre_archivo = os.path.basename(ruta_existente)
                    EJEMPLOS_CACHE[comando] = (imagen_bytes, nombre_archivo)
                    return EJEMPLOS_CACHE[comando], None, False
            except OSError as exc:
                print(f"⚠️ Error leyendo {ruta_existente}: {exc}")

        payload = {
            "id": str(user_id or (ADMIN_IDS[0] if ADMIN_IDS else 0)),
            "monto": "150",
            "nombre": "Luis",
            "digitos": "987",
            "mensaje": "Mensaje",
            "destino": "Plin"
        }

        imagen, error = solicitar_voucher_api(f"/{comando}", payload)
        if not imagen:
            return None, error, False

        ruta_destino = _ruta_guardado_por_defecto(comando)
        nombre_archivo = os.path.basename(ruta_destino)
        try:
            temporal = ruta_destino + ".tmp"
            with open(temporal, "wb") as f:
                f.write(imagen)
            os.replace(temporal, ruta_destino)
        except OSError as exc:
            print(f"⚠️ No se pudo guardar {ruta_destino}: {exc}")

        EJEMPLOS_CACHE[comando] = (imagen, nombre_archivo)
        return EJEMPLOS_CACHE[comando], None, True


def autogenerar_todos_los_vouchers_al_iniciar():
    global AUTOGENERACION_INICIADA
    with BLOQUEO_VOUCHERS:
        if AUTOGENERACION_INICIADA:
            return
        AUTOGENERACION_INICIADA = True

    def _worker():
        os.makedirs(CARPETA_VOUCHERS_EJEMPLOS, exist_ok=True)
        total = len(NOMBRES_SERVICIOS)
        creados = 0
        existentes = 0

        for comando, nombre in NOMBRES_SERVICIOS.items():
            dato, error, fue_generado = obtener_voucher_ejemplo(
                comando=comando,
                user_id=(ADMIN_IDS[0] if ADMIN_IDS else 0)
            )
            if dato:
                if fue_generado:
                    creados += 1
                    print(f"✅ [Auto-Voucher] Guardado {dato[1]} ({nombre})")
                    time.sleep(0.5)
                else:
                    existentes += 1
            else:
                print(f"⚠️ [Auto-Voucher] Error en {nombre} ({comando}): {error}")
                time.sleep(0.5)

        print(
            f"📁 [Auto-Voucher] Completado ({total} servicios): "
            f"{creados} nuevos guardados, {existentes} ya existían en {CARPETA_VOUCHERS_EJEMPLOS}"
        )

    threading.Thread(target=_worker, name="autogenerar-vouchers", daemon=True).start()


def enviar_limite_alcanzado(bot, message, texto):
    link_comprar_bot = f"{LINK_ADMIN}?text=Hola,%20deseo%20comprar%20la%20licencia%20de%20bot%20de%20vouchers%2030%20días%20por%20S/%205"
    link_comprar_app = f"{LINK_ADMIN}?text=Hola,%20deseo%20comprar%20la%20licencia%20de%20app%20de%20yape%20por%20S/%2050"

    botones = types.InlineKeyboardMarkup(row_width=1)
    botones.add(
        types.InlineKeyboardButton("💳 COMPRAR LICENCIA BOT 30 DÍAS (S/ 5)", url=link_comprar_bot),
        types.InlineKeyboardButton("📱 COMPRAR LICENCIA APP DE YAPE (S/ 50)", url=link_comprar_app)
    )
    if LINK_DESCARGA:
        botones.add(types.InlineKeyboardButton("⬇️ DESCARGAR APP GRATIS", url=LINK_DESCARGA))

    promocion = (
        "🇵🇪 <b>¡OFERTA ESPECIAL - ADQUIERE TU ACCESO!</b> 🇵🇪\n\n"
        "🔥 <b>Elige tu mejor opción:</b>\n\n"
        "🤖 <b>Licencia de Bot de Vouchers (30 días):</b> <code>S/ 5.00</code>\n"
        "📱 <b>Licencia de App de Yape:</b> <code>S/ 50.00</code>"
    )
    mensaje = texto + "\n\n" + promocion
    kwargs = {
        "parse_mode": "HTML",
        "reply_markup": botones,
        "reply_to_message_id": message.message_id,
    }
    try:
        send_photo(bot, message.chat.id, photo=URL_IMAGEN_PROMO, caption=mensaje, **kwargs)
    except Exception as exc:
        print(f"No se pudo enviar la imagen promocional: {exc}")
        if isinstance(exc, ApiTelegramException) and exc.error_code == 429:
            return
        bot.send_message(message.chat.id, mensaje, **kwargs)


# ========================================================
# 7. REGISTRAR BETA
# ========================================================

def registrar_beta(bot):
    autogenerar_todos_los_vouchers_al_iniciar()

    def _lista_ejemplos():
        return list(NOMBRES_SERVICIOS.items())

    def _texto_ejemplo(indice):
        servicios = _lista_ejemplos()
        comando, nombre = servicios[indice]
        total = len(servicios)

        return (
            f"🚀 <b>Voucher {nombre} ({indice + 1}/{total})</b>\n\n"
            f"🕹️ <b>Comando:</b>\n"
            f"<code>/{comando} monto|titular|3 dígitos|mensaje|destino</code>\n\n"
            f"✅ <b>Ejemplo de uso:</b>\n\n"
            f"<pre>"
            f"/{comando} 150|Luis\n"
            f"/{comando} 150|Luis|987\n"
            f"/{comando} 150|Luis|987|Mensaje\n"
            f"/{comando} 150|Luis|987||Yape\n"
            f"/{comando} 150|Luis|987|Mensaje|Plin"
            f"</pre>"
        )

    def _botones_ejemplo(indice):
        servicios = _lista_ejemplos()
        total = len(servicios)
        anterior = (indice - 1) % total
        siguiente = (indice + 1) % total

        markup = types.InlineKeyboardMarkup(row_width=3)
        markup.row(
            types.InlineKeyboardButton("⬅️", callback_data=f"ejemplo_{anterior}"),
            types.InlineKeyboardButton(f"{indice + 1}/{total}", callback_data="ejemplo_nada"),
            types.InlineKeyboardButton("➡️", callback_data=f"ejemplo_{siguiente}")
        )
        markup.row(types.InlineKeyboardButton("❌ Cerrar", callback_data="ejemplo_cerrar"))
        return markup

    def _preparar_documento(dato_voucher):
        imagen_bytes, nombre_archivo = dato_voucher
        archivo = io.BytesIO(imagen_bytes)
        archivo.name = nombre_archivo
        archivo.seek(0)
        return archivo

    @bot.message_handler(commands=["ejemplos"])
    def mostrar_ejemplos(message):
        servicios = _lista_ejemplos()
        if not servicios:
            bot.reply_to(message, "⚠️ No hay servicios configurados.", parse_mode="HTML")
            return

        indice = 0
        comando, nombre = servicios[indice]
        dato, error, _ = obtener_voucher_ejemplo(comando, message.from_user.id)

        if not dato:
            bot.reply_to(message, f"❌ <b>No se pudo cargar el ejemplo de {nombre}.</b>\n\n{html.escape(str(error))}", parse_mode="HTML")
            return

        def enviar(document):
            return bot.send_document(
                chat_id=message.chat.id,
                document=document,
                caption=_texto_ejemplo(indice),
                reply_markup=_botones_ejemplo(indice),
                parse_mode="HTML",
                reply_to_message_id=message.message_id
            )

        def enviar_original():
            with _preparar_documento(dato) as document:
                return enviar(document)

        cached_media(bot, ("ejemplo", comando), enviar, original=enviar_original, kind="document")

    @bot.callback_query_handler(func=lambda call: call.data and (call.data or "").startswith("ejemplo_"))
    def navegar_ejemplos(call):
        if call.data == "ejemplo_nada":
            try:
                bot.answer_callback_query(call.id)
            except Exception:
                pass
            return

        if call.data == "ejemplo_cerrar":
            try:
                bot.answer_callback_query(call.id)
            except Exception:
                pass
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            return

        try:
            indice = int(call.data.split("_", 1)[1])
        except Exception:
            return

        servicios = _lista_ejemplos()
        if indice < 0 or indice >= len(servicios):
            return

        comando, nombre = servicios[indice]
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass

        dato, error, _ = obtener_voucher_ejemplo(comando, call.from_user.id)
        if not dato:
            bot.send_message(call.message.chat.id, f"❌ <b>No se pudo cargar el ejemplo de {nombre}.</b>\n\n{html.escape(str(error))}", parse_mode="HTML")
            return

        def editar(document):
            return bot.edit_message_media(
                media=types.InputMediaDocument(
                    media=document, caption=_texto_ejemplo(indice), parse_mode="HTML"
                ),
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=_botones_ejemplo(indice)
            )

        def editar_original():
            with _preparar_documento(dato) as document:
                return editar(document)

        try:
            cached_media(bot, ("ejemplo", comando), editar, original=editar_original, kind="document")
        except Exception as e:
            print(f"⚠️ No se pudo editar el ejemplo: {e}")
            if isinstance(e, ApiTelegramException) and e.error_code == 429:
                return
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            with _preparar_documento(dato) as doc:
                bot.send_document(
                    chat_id=call.message.chat.id,
                    document=doc,
                    caption=_texto_ejemplo(indice),
                    reply_markup=_botones_ejemplo(indice),
                    parse_mode="HTML"
                )

    @bot.message_handler(commands=["resetdb"])
    def resetear_base_datos(message):
        admin_id = message.from_user.id
        if admin_id not in ADMIN_IDS:
            bot.reply_to(message, "❌ <b>No tienes permiso para usar este comando.</b>", parse_mode="HTML")
            return

        partes = message.text.strip().split(maxsplit=1)
        if len(partes) == 1:
            RESET_DB_CONFIRMACIONES[admin_id] = time.time()
            bot.reply_to(
                message,
                "⚠️ <b>CONFIRMAR BORRADO TOTAL</b>\n\n"
                "Para confirmar escribe dentro de 60 segundos:\n\n"
                "<code>/resetdb confirmar</code>",
                parse_mode="HTML"
            )
            return

        if partes[1].strip().lower() != "confirmar":
            bot.reply_to(message, "⚠️ Confirmación inválida. Usa: <code>/resetdb confirmar</code>", parse_mode="HTML")
            return

        tiempo = RESET_DB_CONFIRMACIONES.get(admin_id, 0)
        if not tiempo or (time.time() - tiempo > 60):
            RESET_DB_CONFIRMACIONES.pop(admin_id, None)
            bot.reply_to(message, "⌛ La confirmación expiró. Usa <code>/resetdb</code>.", parse_mode="HTML")
            return

        try:
            GRUPOS_AUTORIZADOS.clear()
            COOLDOWN_GRUPOS.clear()
            COOLDOWN_PRIVADO.clear()
            USOS_USUARIOS_DIARIOS.clear()
            with open(ARCHIVO_GRUPOS, "w", encoding="utf-8") as archivo:
                json.dump({}, archivo, indent=4, ensure_ascii=False)
            _guardar_usos({})
            RESET_DB_CONFIRMACIONES.pop(admin_id, None)
            bot.reply_to(message, "✅ <b>Base de datos reiniciada completamente.</b>", parse_mode="HTML")
        except Exception as e:
            bot.reply_to(message, f"❌ <b>Error al reiniciar:</b> <code>{str(e)}</code>", parse_mode="HTML")

    @bot.message_handler(commands=["miid"])
    def ver_mi_id(message):
        if getattr(message, "sender_chat", None) is not None:
            bot.reply_to(message, "⚠️ <b>Estás enviando como anónimo o como el grupo.</b>", parse_mode="HTML")
            return
        bot.reply_to(
            message,
            f"👤 Telegram ID: <code>{message.from_user.id}</code>\n"
            f"👥 Chat ID: <code>{message.chat.id}</code>",
            parse_mode="HTML"
        )

    @bot.message_handler(commands=["addgrupo", "grupo", "chat"])
    def agregar_grupo(message):
        if message.from_user.id not in ADMIN_IDS:
            return
        try:
            partes = message.text.strip().split(maxsplit=1)
            if len(partes) < 2:
                raise ValueError("Faltan parámetros")

            args = [arg.strip() for arg in partes[1].split("|")]
            if len(args) != 3:
                raise ValueError("Formato incorrecto")

            group_id = int(args[0])
            anti_spam = convertir_antispam(args[1])
            dias_vigencia = int(args[2])

            if group_id >= 0 or anti_spam < 0 or dias_vigencia <= 0:
                raise ValueError("Valores inválidos")

            fecha_expiracion = (_ahora_peru() + timedelta(days=dias_vigencia)).strftime("%Y-%m-%d")

            GRUPOS_AUTORIZADOS[group_id] = {
                "anti_spam": anti_spam,
                "dias_vigencia": dias_vigencia,
                "fecha_expiracion": fecha_expiracion
            }
            guardar_grupos()
            bot.reply_to(
                message,
                f"✅ <b>Grupo Puente Autorizado con Éxito (VIP)</b>\n\n"
                f"🆔 ID del Chat: <code>{group_id}</code>\n"
                f"⏱ AntiSpam: <b>{texto_antispam(anti_spam)}</b>\n"
                f"📅 Duración: <b>{dias_vigencia} días</b>\n"
                f"⏳ Expira el: <b>{fecha_expiracion}</b>\n"
                f"♾️ <b>Estado:</b> Comandos ilimitados y desbloqueados para todos en este grupo.",
                parse_mode="HTML"
            )
        except Exception:
            bot.reply_to(
                message,
                "⚠️ <b>Formato incorrecto para agregar grupo puente.</b>\n\n"
                "Uso:\n"
                "<code>/addgrupo ID_GRUPO | ANTISPAM | DÍAS</code>\n\n"
                "✅ Ejemplo:\n"
                "<code>/addgrupo -1001234567890 | 3s | 15</code>",
                parse_mode="HTML"
            )

    @bot.message_handler(commands=["delgrupo"])
    def eliminar_grupo(message):
        if message.from_user.id not in ADMIN_IDS:
            return
        try:
            group_id = int(message.text.split()[1])
            if group_id in GRUPOS_AUTORIZADOS:
                del GRUPOS_AUTORIZADOS[group_id]
                guardar_grupos()
                COOLDOWN_GRUPOS.pop(group_id, None)
                bot.reply_to(message, f"🗑️ Grupo <code>{group_id}</code> eliminado.", parse_mode="HTML")
            else:
                bot.reply_to(message, "⚠️ El grupo no está registrado.", parse_mode="HTML")
        except Exception:
            bot.reply_to(message, "Uso: <code>/delgrupo [ID_GRUPO]</code>", parse_mode="HTML")

    TODOS_LOS_COMANDOS = list(NOMBRES_SERVICIOS.keys())

    @bot.message_handler(commands=TODOS_LOS_COMANDOS)
    def gestor_vouchers_general(message):
        chat_id = message.chat.id
        if chat_id < 0 and getattr(message, "sender_chat", None) is not None:
            bot.reply_to(message, "⚠️ <b>No puedo identificarte individualmente.</b> Desactiva <b>Ser anónimo</b>.", parse_mode="HTML")
            return

        user_id = message.from_user.id
        comando = message.text.split()[0].replace("/", "").lower()
        if "@" in comando:
            comando = comando.split("@")[0]

        endpoint = f"/{comando}"
        nombre_servicio = NOMBRES_SERVICIOS.get(comando, comando.capitalize())
        texto_completo = message.text.strip()
        partes_comando = texto_completo.split(maxsplit=1)

        if len(partes_comando) == 1:
            mensaje_ayuda = (
                f"⚠️ <b>Formato incorrecto.</b>\n\n"
                f"Uso:\n<code>/{comando} monto|titular|3 dígitos|mensaje|destino</code>\n\n"
                "✅ <b>Ejemplo de uso:</b>\n\n"
                f"<pre>"
                f"/{comando} 150|Luis\n"
                f"/{comando} 150|Luis|987\n"
                f"/{comando} 150|Luis|987|Mensaje\n"
                f"/{comando} 150|Luis|987||Yape\n"
                f"/{comando} 150|Luis|987|Mensaje|Plin"
                f"</pre>"
            )
            bot.reply_to(message, mensaje_ayuda, parse_mode="HTML")
            return

        permitido, info_plan, motivo, con_marca_agua = evaluar_permiso(chat_id, user_id, comando)
        if not permitido:
            if motivo in ["limite_agotado", "grupo_expirado", "requiere_dias"]:
                enviar_limite_alcanzado(bot, message, info_plan)
            elif info_plan:
                bot.reply_to(message, info_plan, parse_mode="HTML")
            return

        args_raw = partes_comando[1]
        parametros = [arg.strip() for arg in args_raw.split("|")]
        monto = parametros[0] if len(parametros) > 0 else "0"
        titular = parametros[1] if len(parametros) > 1 else ""

        payload_voucher = {
            "id": str(user_id),
            "monto": monto,
            "nombre": titular
        }
        if len(parametros) > 2 and parametros[2]:
            payload_voucher["digitos"] = parametros[2]
        if len(parametros) > 3 and parametros[3]:
            payload_voucher["mensaje"] = parametros[3]
        if len(parametros) > 4 and parametros[4]:
            payload_voucher["destino"] = parametros[4]

        msg_espera = bot.reply_to(message, f"⏳ <i>Generando comprobante de <b>{nombre_servicio}</b>...</i>", parse_mode="HTML")

        img_bytes, error = solicitar_voucher_api(endpoint, payload_voucher)

        try:
            bot.delete_message(chat_id, msg_espera.message_id)
        except Exception:
            pass

        if img_bytes:
            if con_marca_agua:
                img_bytes = aplicar_marca_de_agua(img_bytes)

            photo_file = io.BytesIO(img_bytes)
            photo_file.name = "Screenshot_250826.png"
            caption_respuesta = (
                f"✅ <b>Voucher {nombre_servicio} generado</b>\n\n"
                f"💰 <b>Monto:</b> S/ {html.escape(monto)}\n"
                f"👤 <b>Titular:</b> {html.escape(titular)}\n\n"
                "👤 <b>Estado del usuario:</b>\n"
                f"{info_plan}"
            )
            bot.send_document(
                chat_id,
                document=photo_file,
                caption=caption_respuesta,
                reply_to_message_id=message.message_id,
                parse_mode="HTML"
            )

            # Si ya había agotado su consulta gratis, enviar el mensaje promocional abajito
            if motivo == "limite_agotado_watermark":
                enviar_limite_alcanzado(bot, message, info_plan)
        else:
            bot.reply_to(
                message,
                f"⚠️ <b>No se pudo generar el voucher.</b>\n"
                f"{html.escape(str(error))}\n\n"
                f"📌 <b>Formato correcto:</b>\n"
                f"<code>/{comando} monto|titular|3 dígitos|mensaje|destino</code>",
                parse_mode="HTML"
            )
