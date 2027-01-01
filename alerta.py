
import os
import asyncio
import re
import urllib.parse
import urllib.request
import sqlite3
import statistics
import time
import traceback

from telethon import TelegramClient, events
from telethon.sessions import StringSession

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# ==========================================
# CONFIGURAÇÕES
# ==========================================

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELETHON_SESSION = os.environ["TELETHON_SESSION"]

DB_PATH = os.environ.get(
    "DB_PATH", "valladas_precos.db"
)

RADAR_MCP_URL = os.environ.get(
    "RADAR_MCP_URL",
    "https://radardehardware.com.br/mcp"
)

HISTORICO_DIAS = 30
MINIMO_AMOSTRAS = 5

# ==========================================
# PRODUTOS MONITORADOS
# ==========================================

ALERTAS = [
    # PROCESSADORES
    ("Ryzen 5 5600", r"\b5600\s*(?:g|gt|ge|x|xt|t|f)?\b", None),
    ("Ryzen 5 5500", r"\b5500\s*(?:g|gt|ge|x|xt|t|f)?\b", None),

    # NVIDIA
    ("RTX 5050", r"\b5050\b", None),
    ("RTX 5060 Ti", r"\b5060\s*ti\b", None),
    ("RTX 5060", r"\b5060\b(?!\s*ti)", None),
    ("RTX 4060 Ti", r"\b4060\s*ti\b", None),
    ("RTX 4060", r"\b4060\b(?!\s*ti)", None),

    # AMD
    ("RX 7600 XT", r"\b7600\s*xt\b", None),
    ("RX 9060 XT", r"\b9060\s*xt\b", None),
    ("RX 6750 XT", r"\b6750\s*xt\b", None),
    ("RX 7700 XT", r"\b7700\s*xt\b", None),

    # OUTROS COMPONENTES
    ("Fonte 650W", r"fonte.*\b650\s*w", None),
    ("Memória RAM DDR4", r"\bddr4\b", None),
]

IGNORAR = r"notebook|laptop|pc gamer|computador"


# ==========================================
# CONEXÃO COM RADAR MCP
# ==========================================

async def testar_radar():

    print("Conectando ao Radar de Hardware...")

    try:

        async with streamable_http_client(
            RADAR_MCP_URL,
            timeout=30
        ) as (read, write, _):

            async with ClientSession(
                read,
                write
            ) as session:

                await session.initialize()

                resultado = await session.list_tools()

                print("\nRADAR CONECTADO!")
                print("Ferramentas disponíveis:\n")

                for ferramenta in resultado.tools:

                    print("Nome:", ferramenta.name)
                    print("Descrição:", ferramenta.description)
                    print("--------------------------")

                print(
                    "Total de ferramentas:",
                    len(resultado.tools)
                )

                return resultado.tools

    except Exception as erro:

        print("\nERRO DETALHADO DO RADAR:")
        traceback.print_exception(erro)

        print("\nO ValladasBot continuará funcionando.")

        return []


# ==========================================
# BANCO DE DADOS
# ==========================================

def iniciar_banco():

    with sqlite3.connect(DB_PATH) as banco:

        banco.execute("""
            CREATE TABLE IF NOT EXISTS precos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                produto TEXT NOT NULL,
                preco REAL NOT NULL,
                data REAL NOT NULL
            )
        """)

        banco.execute("""
            CREATE INDEX IF NOT EXISTS idx_produto_data
            ON precos (produto, data)
        """)

        banco.commit()


def analisar_historico(produto, preco):

    agora = time.time()
    limite = agora - (HISTORICO_DIAS * 86400)

    with sqlite3.connect(DB_PATH) as banco:

        resultados = banco.execute("""
            SELECT preco
            FROM precos
            WHERE produto = ?
            AND data >= ?
            ORDER BY data DESC
        """, (produto, limite)).fetchall()

        precos = [item[0] for item in resultados]

        repetido = banco.execute("""
            SELECT id
            FROM precos
            WHERE produto = ?
            AND preco = ?
            AND data >= ?
            LIMIT 1
        """, (
            produto,
            preco,
            agora - 43200
        )).fetchone()

        if len(precos) >= MINIMO_AMOSTRAS:

            media = statistics.mean(precos)
            mediana = statistics.median(precos)
            menor = min(precos)

            diferenca = (
                (mediana - preco) / mediana
            ) * 100

            if preco <= mediana * 0.85:
                classificacao = "EXCELENTE OFERTA"

            elif preco <= mediana * 0.93:
                classificacao = "BOA OFERTA"

            elif preco <= mediana * 1.07:
                classificacao = "PREÇO NA MÉDIA"

            else:
                classificacao = "PREÇO ACIMA DA MÉDIA"

            resultado = {
                "classificacao": classificacao,
                "mediana": mediana,
                "media": media,
                "menor": menor,
                "diferenca": diferenca,
                "amostras": len(precos)
            }

        else:

            resultado = {
                "classificacao": "COLETANDO HISTÓRICO",
                "amostras": len(precos)
            }

        if not repetido:

            banco.execute("""
                INSERT INTO precos
                (produto, preco, data)
                VALUES (?, ?, ?)
            """, (produto, preco, agora))

        banco.commit()

        return resultado


# ==========================================
# IDENTIFICAÇÃO DE PREÇOS
# ==========================================

def pegar_preco(texto):

    valor_rs = r"R\$\s*(\d[\d.]*(?:,\d{1,2})?)"

    for padrao in (
        r"(?i:\bpor\b|pre[çc]o)\W{0,12}" + valor_rs,
        valor_rs
    ):

        for bruto in re.findall(padrao, texto):

            valor = float(
                bruto.rstrip(".")
                .replace(".", "")
                .replace(",", ".")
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


# ==========================================
# FORMATAÇÃO DA ANÁLISE
# ==========================================

def formatar_analise(resultado):

    classificacao = resultado["classificacao"]

    if classificacao == "COLETANDO HISTÓRICO":

        return (
            f"📊 Análise: {classificacao}\n"
            f"Amostras anteriores: "
            f"{resultado['amostras']}/{MINIMO_AMOSTRAS}\n"
            "O bot ainda está aprendendo os preços."
        )

    mediana = resultado["mediana"]
    media = resultado["media"]
    menor = resultado["menor"]
    diferenca = resultado["diferenca"]

    if diferenca >= 0:
        comparacao = f"{diferenca:.1f}% abaixo da mediana"
    else:
        comparacao = f"{abs(diferenca):.1f}% acima da mediana"

    return (
        f"📊 Análise: {classificacao}\n"
        f"Mediana observada: R$ {mediana:.2f}\n"
        f"Média observada: R$ {media:.2f}\n"
        f"Menor preço observado: R$ {menor:.2f}\n"
        f"Comparação: {comparacao}\n"
        f"Amostras: {resultado['amostras']}\n\n"
        "⚠️ Comparação baseada nos anúncios "
        "monitorados pelo ValladasBot."
    )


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

    iniciar_banco()

    client = TelegramClient(
        StringSession(TELETHON_SESSION),
        API_ID,
        API_HASH
    )

    await client.connect()

    if not await client.is_user_authorized():

        raise RuntimeError(
            "Sessão do Telegram inválida."
        )

    eu = (await client.get_me()).id

    await asyncio.to_thread(
        avisar,
        eu,
        "🟢 ValladasBot ligado!\n"
        "Monitoramento e análise de preços ativados."
    )

    @client.on(events.NewMessage(
        func=lambda e: e.is_group or e.is_channel
    ))

    async def nova(event):

        achado = avaliar(event.raw_text or "")

        if achado:

            nome, preco = achado

            try:

                resultado = await asyncio.to_thread(
                    analisar_historico,
                    nome,
                    preco
                )

                chat = await event.get_chat()

                mensagem = (
                    f"🔥 {nome}\n"
                    f"💰 Preço: R$ {preco:.2f}\n\n"
                    f"{formatar_analise(resultado)}\n\n"
                    f"📢 Grupo: {chat.title}\n\n"
                    f"{event.raw_text}"
                )

                await asyncio.to_thread(
                    avisar,
                    eu,
                    mensagem
                )

            except Exception as erro:

                print(
                    "Falha ao processar anúncio:",
                    erro
                )

    print("ValladasBot iniciado!")
    print("Monitorando grupos...")
    print("Análise histórica ativada!")
    print("Banco de preços:", DB_PATH)

    await client.run_until_disconnected()


# ==========================================
# EXECUÇÃO
# ==========================================

async def iniciar():

    await testar_radar()

    await main()


if __name__ == "__main__":

    asyncio.run(iniciar())
