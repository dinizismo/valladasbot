
import os
import asyncio
import re
import urllib.parse
import urllib.request
import sqlite3
import statistics
import time
import traceback
import json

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

DB_PATH = os.environ.get("DB_PATH", "valladas_precos.db")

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
    ("Ryzen 5 5600", r"\b5600\s*(?:g|gt|ge|x|xt|t|f)?\b", None),
    ("Ryzen 5 5500", r"\b5500\s*(?:g|gt|ge|x|xt|t|f)?\b", None),

    ("RTX 5050", r"\b5050\b", None),
    ("RTX 5060 Ti", r"\b5060\s*ti\b", None),
    ("RTX 5060", r"\b5060\b(?!\s*ti)", None),
    ("RTX 4060 Ti", r"\b4060\s*ti\b", None),
    ("RTX 4060", r"\b4060\b(?!\s*ti)", None),

    ("RX 7600 XT", r"\b7600\s*xt\b", None),
    ("RX 9060 XT", r"\b9060\s*xt\b", None),
    ("RX 6750 XT", r"\b6750\s*xt\b", None),
    ("RX 7700 XT", r"\b7700\s*xt\b", None),

    ("Fonte 650W", r"fonte.*\b650\s*w", None),
    ("Memória RAM DDR4", r"\bddr4\b", None),
]

IGNORAR = r"notebook|laptop|pc gamer|computador"

# ==========================================
# RADAR DE HARDWARE
# ==========================================

def identificar_radar(nome, texto):

    if "Ryzen" in nome:
        variante = re.search(
            r"5600\s*(g|gt|ge|x|xt)?|5500\s*(g|gt|ge|x|xt)?",
            texto,
            re.IGNORECASE
        )

        modelo = re.sub(r"\s+", "", variante.group()).lower() if variante else nome.lower()

        return (
            "detalhe_do_processador",
            "ryzen-5-" + modelo.replace("ryzen", "").replace("5", "", 1)
            if False else "ryzen-5-" + re.sub(r"^ryzen\s*5\s*", "", nome, flags=re.I).lower().replace(" ", "")
        )

    if nome.startswith(("RTX", "RX")):

        slug = nome.lower().replace(" ", "-")

        return "detalhe_do_chip_de_video", slug

    if "Memória" in nome:
        return "buscar_memoria_ram", None

    return None, None


def montar_argumentos(ferramenta, produto, slug, texto):

    schema = getattr(ferramenta, "inputSchema", {}) or {}

    propriedades = schema.get("properties", {})
    obrigatorios = schema.get("required", [])

    argumentos = {}

    for campo, definicao in propriedades.items():

        chave = campo.lower()
        descricao = str(definicao.get("description", "")).lower()

        if "slug" in chave:
            argumentos[campo] = slug

        elif any(x in chave for x in ("query", "busca", "termo", "texto")):
            if "Memória" in produto:
                argumentos[campo] = "DDR4 8GB 3200MHz desktop"
            else:
                argumentos[campo] = produto

        elif "capacidade" in chave:
            argumentos[campo] = 8

        elif "velocidade" in chave or "frequencia" in chave:
            argumentos[campo] = 3200

        elif "formato" in chave:
            argumentos[campo] = "desktop"

        elif "marca" in chave:
            argumentos[campo] = None

        elif "preco" in chave and "max" in chave:
            argumentos[campo] = None

        elif "ddr" in chave or "tipo_memoria" in chave:
            argumentos[campo] = "DDR4"

        elif "limite" in chave or "limit" in chave:
            argumentos[campo] = 10

        elif campo in obrigatorios:
            if "memoria" in descricao:
                argumentos[campo] = "DDR4 8GB 3200MHz desktop"
            else:
                argumentos[campo] = slug or produto

    return {
        chave: valor
        for chave, valor in argumentos.items()
        if valor is not None
    }


def extrair_resposta(resultado):

    partes = []

    estruturado = getattr(resultado, "structuredContent", None)

    if estruturado:
        partes.append(
            json.dumps(estruturado, ensure_ascii=False, default=str)
        )

    for item in getattr(resultado, "content", []):

        if hasattr(item, "text"):
            partes.append(item.text)

    return "\n".join(partes) or str(resultado)


async def consultar_radar(nome, texto):

    ferramenta_nome, slug = identificar_radar(nome, texto)

    if not ferramenta_nome:
        return None

    print("Consultando Radar:", nome)

    try:

        async with streamable_http_client(
            RADAR_MCP_URL,
            timeout=30
        ) as (read, write, _):

            async with ClientSession(read, write) as session:

                await session.initialize()

                ferramentas = await session.list_tools()

                ferramenta = next(
                    (
                        item for item in ferramentas.tools
                        if item.name == ferramenta_nome
                    ),
                    None
                )

                if not ferramenta:

                    print("Ferramenta não encontrada:", ferramenta_nome)

                    return None

                argumentos = montar_argumentos(
                    ferramenta,
                    nome,
                    slug,
                    texto
                )

                print("Ferramenta:", ferramenta_nome)
                print("Argumentos:", argumentos)

                resultado = await session.call_tool(
                    ferramenta_nome,
                    arguments=argumentos
                )

                if getattr(resultado, "isError", False):
                    print("Erro retornado pelo Radar:", extrair_resposta(resultado))
                    return None

                resposta = extrair_resposta(resultado)

                print("Radar consultado com sucesso!")

                return resposta

    except Exception as erro:

        print("ERRO AO CONSULTAR RADAR:")
        traceback.print_exception(erro)

        return None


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

        if repetido:
            return None

        resultados = banco.execute("""
            SELECT preco
            FROM precos
            WHERE produto = ?
            AND data >= ?
        """, (produto, limite)).fetchall()

        precos = [item[0] for item in resultados]

        if len(precos) >= MINIMO_AMOSTRAS:

            mediana = statistics.median(precos)
            media = statistics.mean(precos)
            menor = min(precos)

            diferenca = ((mediana - preco) / mediana) * 100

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

        banco.execute("""
            INSERT INTO precos
            (produto, preco, data)
            VALUES (?, ?, ?)
        """, (produto, preco, agora))

        banco.commit()

        return resultado


# ==========================================
# COMPARAÇÃO COM O RADAR
# ==========================================

def extrair_media_radar(texto):

    if not texto:
        return None

    padroes = [
        r"m[eé]dia.{0,50}?R\$\s*([\d.]+,\d{2})",
        r"m[eé]dia.{0,50}?R\$\s*([\d.]+)",
    ]

    for padrao in padroes:

        resultado = re.search(
            padrao,
            texto,
            re.IGNORECASE | re.DOTALL
        )

        if resultado:

            try:
                return float(
                    resultado.group(1)
                    .replace(".", "")
                    .replace(",", ".")
                )
            except ValueError:
                pass

    return None


def comparar_radar(preco, resposta):

    if not resposta:
        return (
            "⚠️ Radar indisponível nesta consulta.\n"
            "Não foi possível confirmar o preço atual do mercado."
        )

    media = extrair_media_radar(resposta)

    if media:

        diferenca = ((media - preco) / media) * 100

        if preco <= media * 0.85:
            classificacao = "EXCELENTE OFERTA"

        elif preco <= media * 0.93:
            classificacao = "BOA OFERTA"

        elif preco <= media * 1.07:
            classificacao = "PREÇO NA MÉDIA"

        else:
            classificacao = "PREÇO ACIMA DA MÉDIA"

        return (
            f"🌐 RADAR DE HARDWARE\n"
            f"Classificação: {classificacao}\n"
            f"Média de mercado: R$ {media:.2f}\n"
            f"Anúncio: R$ {preco:.2f}\n"
            f"Diferença: {abs(diferenca):.1f}% "
            f"{'abaixo' if diferenca >= 0 else 'acima'} da média."
        )

    return (
        "🌐 RADAR DE HARDWARE\n"
        "Consulta realizada, mas não foi possível "
        "identificar automaticamente a média de mercado.\n\n"
        f"Resultado da consulta:\n{resposta[:1800]}"
    )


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
# FORMATAÇÃO DO HISTÓRICO
# ==========================================

def formatar_analise(resultado):

    if not resultado:
        return ""

    classificacao = resultado["classificacao"]

    if classificacao == "COLETANDO HISTÓRICO":

        return (
            f"📊 Histórico: {classificacao}\n"
            f"Amostras anteriores: "
            f"{resultado['amostras']}/{MINIMO_AMOSTRAS}\n"
            "O bot ainda está aprendendo os preços."
        )

    return (
        f"📊 Histórico local: {classificacao}\n"
        f"Mediana: R$ {resultado['mediana']:.2f}\n"
        f"Média: R$ {resultado['media']:.2f}\n"
        f"Menor preço: R$ {resultado['menor']:.2f}\n"
        f"Amostras: {resultado['amostras']}"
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
        raise RuntimeError("Sessão do Telegram inválida.")

    eu = (await client.get_me()).id

    await asyncio.to_thread(
        avisar,
        eu,
        "🟢 ValladasBot ligado!\n"
        "Monitoramento de anúncios ativado.\n"
        "Radar de Hardware integrado."
    )

    @client.on(events.NewMessage(
        func=lambda e: e.is_group or e.is_channel
    ))

    async def nova(event):

        texto = event.raw_text or ""

        achado = avaliar(texto)

        if not achado:
            return

        nome, preco = achado

        try:

            resultado = await asyncio.to_thread(
                analisar_historico,
                nome,
                preco
            )

            if resultado is None:
                print("Anúncio repetido ignorado:", nome, preco)
                return

            print("Anúncio encontrado:", nome, preco)

            resposta_radar = await consultar_radar(
                nome,
                texto
            )

            analise_radar = comparar_radar(
                preco,
                resposta_radar
            )

            analise_local = formatar_analise(resultado)

            chat = await event.get_chat()

            mensagem = (
                f"🔥 {nome}\n"
                f"💰 Preço anunciado: R$ {preco:.2f}\n\n"
                f"{analise_radar}\n\n"
                f"{analise_local}\n\n"
                f"📢 Grupo: {chat.title}\n\n"
                f"🔗 ANÚNCIO ORIGINAL:\n"
                f"{texto[:1300]}"
            )

            await asyncio.to_thread(
                avisar,
                eu,
                mensagem
            )

            print("Notificação enviada:", nome)

        except Exception as erro:

            print("Falha ao processar anúncio:")
            traceback.print_exception(erro)

    print("ValladasBot iniciado!")
    print("Monitorando grupos...")
    print("Radar de Hardware integrado!")
    print("Análise histórica ativada!")
    print("Banco de preços:", DB_PATH)

    await client.run_until_disconnected()


# ==========================================
# EXECUÇÃO
# ==========================================

async def iniciar():

    await main()


if __name__ == "__main__":

    asyncio.run(iniciar())
