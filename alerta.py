import asyncio, re, urllib.parse, urllib.request
from telethon import TelegramClient, events

# ===== PREENCHA AQUI (não mostre esses dados a ninguém) =====
API_ID = 123456                  # de my.telegram.org
API_HASH = "cole_o_api_hash"     # de my.telegram.org
BOT_TOKEN = "cole_o_token"       # do @BotFather

# ===== O QUE VIGIAR: nome, texto que precisa ter, preço máximo =====
ALERTAS = [
    ("Ryzen 5 5600", r"(ryzen|r5).*\b5600\b|\b5600\b.*ryzen", 850),
    ("Ryzen 5 5500", r"(ryzen|r5).*\b5500\b|\b5500\b.*ryzen", 600),
    ("RTX 5060",     r"\b5060\b(?!\s*ti)",                    3300),
    ("Fonte 650W",   r"fonte.*\b650\s*w",                     330),
]
IGNORAR = r"notebook|laptop|pc gamer|computador|\bkit\b"


def pegar_preco(texto):
    """Prefere o valor depois de "por" ou "Preço"; senão, o primeiro a partir de 150."""
    valor_rs = r"R\$\s*(\d[\d.]*(?:,\d{1,2})?)"
    for padrao in (r"(?i:\bpor\b|pre[çc]o)\W{0,12}" + valor_rs, valor_rs):
        for bruto in re.findall(padrao, texto):
            valor = float(bruto.rstrip(".").replace(".", "").replace(",", "."))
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
        if re.search(padrao, plano) and preco <= maximo:
            return nome, preco
    return None


def avisar(chat_id, mensagem):
    dados = urllib.parse.urlencode({"chat_id": chat_id, "text": mensagem[:4000]}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", dados, timeout=20)


async def main():
    client = TelegramClient("minha_sessao", API_ID, API_HASH)
    await client.start()  # pede seu número e o código na primeira vez
    eu = (await client.get_me()).id
    await asyncio.to_thread(avisar, eu, "Alerta ligado!")

    @client.on(events.NewMessage(func=lambda e: e.is_group or e.is_channel))
    async def nova(event):
        achado = avaliar(event.raw_text)
        if achado:
            nome, preco = achado
            chat = await event.get_chat()
            try:
                await asyncio.to_thread(
                    avisar, eu,
                    f"🔥 {nome} por R$ {preco:.2f}\nGrupo: {chat.title}\n\n{event.raw_text}")
            except Exception as erro:
                print("Falha ao avisar:", erro)

    print("Vigiando... (Ctrl+C para parar)")
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
