"""
Comunidade VIP Bot
Telegram + Mercado Pago PIX
"""

import os
import logging
from dotenv import load_dotenv

load_dotenv()

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatInviteLink
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    ContextTypes, MessageHandler, filters
)

from config import PLANOS, MENSAGEM_BOAS_VINDAS, MENSAGEM_APOS_PAGAMENTO
from mercadopago import criar_pagamento_pix, verificar_status

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GRUPO_VIP_ID   = int(os.getenv("GRUPO_VIP_ID", "0"))
ADMIN_ID        = int(os.getenv("ADMIN_ID", "0"))

# estado[user_id] = { etapa, plano_key, nome, payment_id }
estado: dict[int, dict] = {}


def teclado_planos():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⭐ Basic Vitalício — R$ 19,90", callback_data="plano_basic")],
        [InlineKeyboardButton("👑 VIP Vitalício — R$ 24,90",  callback_data="plano_vip")],
    ])

def teclado_verificar():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Já paguei — verificar agora", callback_data="verificar")],
        [InlineKeyboardButton("⬅️ Escolher outro plano",        callback_data="voltar")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import random
    estado.pop(update.effective_user.id, None)
    banners = ["banner.jpg", "banner (2).jpg", "banner (3).jpg"]
    banner = random.choice(banners)
    try:
        with open(banner, "rb") as foto:
            await update.message.reply_photo(
                photo=foto,
                caption=MENSAGEM_BOAS_VINDAS,
                parse_mode="Markdown",
                reply_markup=teclado_planos()
            )
    except FileNotFoundError:
        await update.message.reply_text(
            MENSAGEM_BOAS_VINDAS,
            parse_mode="Markdown",
            reply_markup=teclado_planos()
        )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    data = query.data

    # ── Voltar ──
    if data == "voltar":
        estado.pop(user.id, None)
        await context.bot.send_message(
            chat_id=user.id,
            text=MENSAGEM_BOAS_VINDAS,
            parse_mode="Markdown",
            reply_markup=teclado_planos()
        )
        return

    # ── Verificar pagamento ──
    if data == "verificar":
        info = estado.get(user.id)
        if not info or info.get("etapa") != "aguardando_pagamento":
            await context.bot.send_message(
                chat_id=user.id,
                text="⚠️ Nenhum pagamento pendente. Escolha um plano:",
                reply_markup=teclado_planos()
            )
            return

        await context.bot.send_message(chat_id=user.id, text="🔍 Verificando pagamento...")

        st = await verificar_status(info["payment_id"])

        if st == "approved":
            await liberar_acesso(context, user.id, info["nome"], PLANOS[info["plano_key"]]["nome"])
        else:
            await context.bot.send_message(
                chat_id=user.id,
                text="⏳ Pagamento ainda não identificado.\n\nAguarde alguns segundos e tente novamente.",
                reply_markup=teclado_verificar()
            )
        return

    # ── Selecionou plano → pede nome ──
    if data.startswith("plano_"):
        plano_key = data.replace("plano_", "")
        if plano_key not in PLANOS:
            await context.bot.send_message(chat_id=user.id, text="Plano não encontrado.")
            return

        estado[user.id] = {"etapa": "nome", "plano_key": plano_key}
        plano = PLANOS[plano_key]

        await context.bot.send_message(
            chat_id=user.id,
            text=(
                f"Ótimo! Você escolheu o *{plano['nome']}* 🎉\n\n"
                f"👤 Digite seu *nome completo* para gerar o PIX:"
            ),
            parse_mode="Markdown"
        )


async def handle_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user  = update.effective_user
    texto = update.message.text.strip()
    info  = estado.get(user.id)

    if not info or info.get("etapa") != "nome":
        await update.message.reply_text(
            "Use /start para começar! 😊",
            reply_markup=teclado_planos()
        )
        return

    if len(texto) < 3:
        await update.message.reply_text("Por favor, digite seu nome completo.")
        return

    info["nome"] = texto
    info["etapa"] = "gerando"

    plano = PLANOS[info["plano_key"]]
    await update.message.reply_text("⏳ Gerando seu PIX...")

    try:
        pix = await criar_pagamento_pix(
            plano_nome=plano["nome"],
            valor=plano["preco"],
            user_id=user.id,
            user_nome=texto
        )

        info["payment_id"] = pix["payment_id"]
        info["etapa"] = "aguardando_pagamento"

        msg = (
            f"✅ *PIX gerado com sucesso!*\n\n"
            f"*{plano['nome']}*\n"
            f"{plano['descricao']}\n\n"
            f"💰 Valor: *R$ {plano['preco']:.2f}*\n\n"
            f"📋 *Copia e Cola:*\n`{pix['qr_code']}`\n\n"
            "Após pagar clique no botão abaixo 👇"
        )

        await update.message.reply_text(
            msg,
            parse_mode="Markdown",
            reply_markup=teclado_verificar()
        )

    except Exception as e:
        logging.error(f"Erro ao gerar PIX: {e}")
        info["etapa"] = "nome"
        await update.message.reply_text(
            "❌ Erro ao gerar pagamento. Digite seu nome novamente:"
        )


async def liberar_acesso(context: ContextTypes.DEFAULT_TYPE, user_id: int, nome: str, plano_nome: str):
    try:
        invite: ChatInviteLink = await context.bot.create_chat_invite_link(
            chat_id=GRUPO_VIP_ID,
            member_limit=1,
            name=f"Acesso {user_id}"
        )

        await context.bot.send_message(
            chat_id=user_id,
            text=(
                f"{MENSAGEM_APOS_PAGAMENTO}\n\n"
                f"👇 *Seu link exclusivo:*\n{invite.invite_link}\n\n"
                "⚠️ Link de uso único e pessoal. Não compartilhe!"
            ),
            parse_mode="Markdown"
        )

        if ADMIN_ID:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"💰 *Nova venda!*\n\n"
                    f"👤 {nome} (`{user_id}`)\n"
                    f"📦 {plano_nome}"
                ),
                parse_mode="Markdown"
            )

        estado.pop(user_id, None)
        logging.info(f"Acesso liberado: {user_id} — {plano_nome}")

    except Exception as e:
        logging.error(f"Erro ao liberar acesso: {e}")


def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_texto))

    logging.info("🤖 Bot online!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
