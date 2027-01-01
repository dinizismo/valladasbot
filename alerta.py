
import os
import asyncio
import re
import urllib.parse
import urllib.request

from telethon import TelegramClient, events
from telethon.sessions import StringSession

# ==========================================
# CONFIGURAÇÕES
# ==========================================

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELETHON_SESSION = os.environ["TELETHON_SESSION"]

# ==========================================
# PRODUTOS MONITORADOS
# ==========================================

ALERTAS = [
    ("Ryzen 5 5600", r"\b5600\s*(?:g|gt|ge|x|xt|t|f)?\b"),
    ("Ryzen 5 5500", r"\b5500\s*(?:g|gt|ge|x|xt|t|f)?\b"),

    ("RTX 5050", r"\b5050\b"),
    ("RTX 5060 Ti", r"\b5060\s*ti\b"),
    ("RTX 5060", r"\b5060\b(?!\s*ti)"),
    ("RTX 4060 Ti", r"\b4060\s*ti\b"),
    ("RTX 4060", r"\b4060\b(?!\s*ti)"),

    ("RX 7600 XT", r"\b7600\s*xt\b"),
    ("RX 9060 XT", r"\b9060\s*xt\b"),
    ("RX 6750 XT", r"\b6750\s*xt\b"),
    ("RX 7700 XT", r"\b7700\s*xt\b"),

    ("Fonte 650W", r"\bfonte\b.{0,40}\b650\s*w\b"),

    ("Memória RAM DDR4 8GB", r"\bddr4\b.{0,40}\b8\s*gb\b|\b8\s*gb\b.{0,40}\bddr4\b"),
    ("Memória RAM DDR4 16GB", r"\bddr4\b.{0,40}\b16\s*gb\b|\b16\s*gb\b.{0,40}\bddr4\b"),
]

# ==========================================
# IDENTIFICAÇÃO DOS PRODUTOS
# ==========================================

def avaliar(texto):

    plano = " ".join(texto.lower().split())

    for nome, padrao in ALERTAS:
        if re.search(padrao, plano, re.IGNORECASE):
            return nome

    return None


# ==========================================
# NOTIFICAÇÕES TELEGRAM
# ==========================================

def avisar(chat_id, mensagem):

    dados = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": mensagem[:4000]
    }).encode()

    with urllib.request.urlopen(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        dados,
        timeout=20
    ) as resposta:
        resposta.read()


# ==========================================
# INICIALIZAÇÃO DO BOT
# ==========================================

async def main():

    client = TelegramClient(
        StringSession(TELETHON_SESSION),
        API_ID,
        API_HASH
    )

    await client.connect()

    if not await client.is_user_authorized():
        raise RuntimeError("Sessão do Telegram inválida.")

    eu = (await client.get_me()).id

    await asyncio.to_thread(
        avisar,
        eu,
        "🟢 ValladasBot ligado!\n"
        "Monitoramento de produtos ativado."
    )

    @client.on(events.NewMessage(
        func=lambda e: e.is_group or e.is_channel
    ))
    async def nova(event):

        texto = event.raw_text or ""

        if not texto:
            return

        nome = avaliar(texto)

        if not nome:
            return

        try:

            chat = await event.get_chat()

            mensagem = (
                f"🔔 PRODUTO ENCONTRADO\n\n"
                f"📦 Produto: {nome}\n"
                f"📢 Grupo: {getattr(chat, 'title', 'Grupo desconhecido')}\n\n"
                f"📩 MENSAGEM ORIGINAL:\n"
                f"{texto[:3500]}"
            )

            await asyncio.to_thread(
                avisar,
                eu,
                mensagem
            )

            print("Notificação enviada:", nome)

        except Exception as erro:

            print("Falha ao processar anúncio:", erro)

    print("ValladasBot iniciado!")
    print("Monitorando grupos...")
    print("Lista de produtos ativada!")
    print("Análise de preços desativada.")
    print("Radar de Hardware desativado.")

    await client.run_until_disconnected()


# ==========================================
# EXECUÇÃO
# ==========================================

async def iniciar():
    await main()


if __name__ == "__main__":
    asyncio.run(iniciar())
