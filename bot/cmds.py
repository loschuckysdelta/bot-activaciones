from bot.media import send_photo, edit_photo

from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

def registrar_cmds(bot):

    # URLs de las 3 imágenes en Postimages
    URL_IMAGEN_PRINCIPAL = "https://i.postimg.cc/g0gWGQK2/image.png"
    URL_IMAGEN_ACTIVACIONES = "https://i.postimg.cc/HkpWHwgC/image.png"
    URL_IMAGEN_VOUCHERS = "https://i.postimg.cc/zBDGjTxv/image.png"

    # Enlaces configurables
    URL_COMPRA_CREDITOS = "https://t.me/tuchuckynet_x"
    URL_PLAN_VOUCHERS = "https://t.me/tuchuckynet_x"

    # Textos de las secciones
    TEXTO_PRINCIPAL = (
        "📋 <b>COMANDOS DISPONIBLES</b>\n\n"
        "Selecciona una sección:"
    )

    TEXTO_ACTIVACIONES = (
        "🚀 <b>ACTIVACIONES YAPE</b>\n\n"
        "/activate correo@gmail.com\n"
        "Activa una cuenta de un cliente registrado.\n\n"
        "/token\n"
        "Genera token de autocompletado.\n\n"
        "/info correo@gmail.com\n"
        "Ver información del cliente.\n\n"
        "/historial\n"
        "Ver el historial de tus activaciones."
    )

    def _bloque_comando(num: int, nombre: str, cmd: str) -> str:
        return (
            f"{num}. <b>{nombre}</b> ✅\n"
            f"- Formato: <code>/{cmd} 150|Luis</code>\n"
            f"- Formato: <code>/{cmd} 150|Luis|987</code>\n"
            f"- Formato: <code>/{cmd} 150|Luis|987654321</code>\n"
            f"- Formato: <code>/{cmd} 150|Luis|987|Mensaje</code>\n"
            f"- Formato: <code>/{cmd} 150|Luis|987654321||Yape</code>\n"
            f"- Formato: <code>/{cmd} 150|Luis|987|Mensaje|Plin</code>"
        )

    # Bloques de los 15 comandos de vouchers (agrupados en 8 páginas)
    BLOQUES_VOUCHERS = [
        # Página 1/8
        f"{_bloque_comando(1, 'Yape', 'yape')}\n\n{_bloque_comando(2, 'Plin', 'plin')}",
        # Página 2/8
        f"{_bloque_comando(3, 'Bim', 'bim')}\n\n{_bloque_comando(4, 'Sip', 'sip')}",
        # Página 3/8
        f"{_bloque_comando(5, 'Agora', 'agora')}\n\n{_bloque_comando(6, 'Lemon', 'lemon')}",
        # Página 4/8
        f"{_bloque_comando(7, 'Panda', 'panda')}\n\n{_bloque_comando(8, 'Prexpe', 'prexpe')}",
        # Página 5/8
        f"{_bloque_comando(9, 'BCP', 'bcp')}\n\n{_bloque_comando(10, 'IBK', 'ibk')}",
        # Página 6/8
        f"{_bloque_comando(11, 'BBVA', 'bbva')}\n\n{_bloque_comando(12, 'Scotiabank', 'scotiabank')}",
        # Página 7/8
        f"{_bloque_comando(13, 'Falabella', 'falabella')}\n\n{_bloque_comando(14, 'Ripley', 'ripley')}",
        # Página 8/8
        f"{_bloque_comando(15, 'Caja', 'caja')}",
    ]

    TOTAL_PAGINAS = len(BLOQUES_VOUCHERS)
    TOTAL_COMANDOS = 15

    def texto_vouchers(pagina: int = 1) -> str:
        idx = max(0, min(pagina - 1, TOTAL_PAGINAS - 1))
        return (
            "⭐ <b>PLAN VOUCHERS</b>\n"
            f"📂 Página {idx + 1}/{TOTAL_PAGINAS} · {TOTAL_COMANDOS} comandos\n\n"
            f"{BLOQUES_VOUCHERS[idx]}\n\n"
            "🎁 Tienes 2 vouchers diarios gratis"
        )

    # Teclados
    def teclado_principal():
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🚀 ACTIVACIONES YAPE", callback_data="menu_activaciones"))
        markup.add(InlineKeyboardButton("⭐ PLAN VOUCHERS", callback_data="menu_vouchers_p1"))
        return markup

    def teclado_activaciones():
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("💰 Compra de Créditos", url=URL_COMPRA_CREDITOS))
        markup.add(InlineKeyboardButton("🔙 Volver", callback_data="menu_principal"))
        return markup

    def teclado_vouchers(pagina: int = 1):
        prev_pag = TOTAL_PAGINAS if pagina <= 1 else pagina - 1
        next_pag = 1 if pagina >= TOTAL_PAGINAS else pagina + 1

        markup = InlineKeyboardMarkup()
        markup.row(
            InlineKeyboardButton("⬅️ Atrás", callback_data=f"menu_vouchers_p{prev_pag}"),
            InlineKeyboardButton("🏠 Menú", callback_data="menu_principal"),
            InlineKeyboardButton("Siguiente ➡️", callback_data=f"menu_vouchers_p{next_pag}"),
        )
        markup.add(InlineKeyboardButton("⭐ Adquirir plan vouchers", url=URL_PLAN_VOUCHERS))
        return markup

    # Comando /cmds (y alias)
    @bot.message_handler(commands=["cmds", "commands", "help"])
    def cmds(message):
        send_photo(
            bot,
            message.chat.id,
            photo=URL_IMAGEN_PRINCIPAL,
            caption=TEXTO_PRINCIPAL,
            parse_mode="HTML",
            reply_markup=teclado_principal()
        )

    # Manejador de los botones inline
    @bot.callback_query_handler(func=lambda call: bool(call.data) and call.data.startswith("menu_"))
    def callback_menu(call):
        # Confirmar el toque inmediatamente para quitar la rueda de espera.
        bot.answer_callback_query(call.id)
        chat_id = call.message.chat.id
        message_id = call.message.message_id

        data = call.data
        if data == "menu_principal":
            foto, texto, markup = URL_IMAGEN_PRINCIPAL, TEXTO_PRINCIPAL, teclado_principal()
        elif data == "menu_activaciones":
            foto, texto, markup = URL_IMAGEN_ACTIVACIONES, TEXTO_ACTIVACIONES, teclado_activaciones()
        elif data.startswith("menu_vouchers_p"):
            try:
                pagina = int(data.replace("menu_vouchers_p", ""))
            except ValueError:
                pagina = 1
            pagina = max(1, min(pagina, TOTAL_PAGINAS))
            foto, texto, markup = URL_IMAGEN_VOUCHERS, texto_vouchers(pagina), teclado_vouchers(pagina)
        else:
            return

        try:
            edit_photo(
                bot,
                foto,
                chat_id=chat_id,
                message_id=message_id,
                caption=texto,
                parse_mode="HTML",
                reply_markup=markup
            )
        except Exception as error:
            # Si Telegram no permite editar (mensaje viejo/sin foto), no bloquear el bot.
            print(f"[CMDS] No se pudo actualizar el menú: {error}")