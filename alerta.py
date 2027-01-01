
import os
import asyncio
import re
import urllib.parse
import urllib.request

from telethon import TelegramClient, events
from telethon.sessions import StringSession

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELETHON_SESSION = os.environ["TELETHON_SESSION"]

# Todos os produtos sem limite máximo de preço.

ALERTAS = [
    # PROCESSADORES RYZEN 5 5500 E 5600
    ("Ryzen 5 5600", r"\b5600\s*(?:g|gt|ge|x|xt|t|f)?\b", None),
    ("Ryzen 5 5500", r"\b5500\s*(?:g|gt|ge|x|xt|t|f)?\b", None),

    # PLACAS DE VÍDEO NVIDIA
    ("RTX 5050", r"\b5050\b", None),
    ("RTX 5060 Ti", r"\b5060\s*ti\b", None),
    ("RTX 5060", r"\b5060\b(?!\s*ti)", None),
    ("RTX 4060 Ti", r"\b4060\s*ti\b", None),
    ("RTX 4060", r"\b4060\b(?!\s*ti)", None),

    # PLACAS DE VÍDEO AMD
    ("RX 7600 XT", r"\b7600\s*xt\b", None),
    ("RX 9060 XT", r"\b9060\s*xt\b", None),
    ("RX 6750 XT", r"\b6750\s*xt\b", None),
    ("RX 7700 XT", r"\b7700\s*xt\b", None),

    # OUTROS COMPONENTES
    ("Fonte 650W", r"fonte.*\b650\s*w", None),
    ("Memória RAM DDR4", r"\bddr4\b", None),
]

IGNORAR = r"notebook|laptop|pc gamer|computador"


def pegar_preco(texto):
    valor_rs = r"R\$\s*(\d[\d.]*(?:,\d{1,2})?)"

    for padrao in (
        r"(?i:\bpor\b|pre[çc]o)\W{0,12}" + valor_rs,
        valor_rs
    ):
        for bruto in re.findall(padrao, texto):
            valor = float(
                bruto.rstrip(".").replace(".", "").replace(",", ".")
            )

            if valor >= 150:
                return valor

    return None


def avaliar(texto):
    plano = " ".join(texto.lower().split())

    if re.search(IGNORAR, plano):
        return None

    preco = pegar_preco(texto)

    if preco is None:
        return None

    for nome, padrao, maximo in ALERTAS:
        if re.search(padrao, plano) and (
            maximo is None or preco <= maximo
        ):
            return nome, preco

    return None


def avisar(chat_id, mensagem):
    dados = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": mensagem[:4000]
    }).encode()

    urllib.request.urlopen(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        dados,
        timeout=20
    )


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
        avisar, eu, "ValladasBot ligado!"
    )

    @client.on(events.NewMessage(
        func=lambda e: e.is_group or e.is_channel
    ))
    async def nova(event):
        achado = avaliar(event.raw_text or "")

        if achado:
            nome, preco = achado
            chat = await event.get_chat()

            try:
                await asyncio.to_thread(
                    avisar,
                    eu,
                    f"🔥 {nome} por R$ {preco:.2f}\n"
                    f"Grupo: {chat.title}\n\n{event.raw_text}"
                )
            except Exception as erro:
                print("Falha ao avisar:", erro)

    print("Vigiando grupos...")
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
