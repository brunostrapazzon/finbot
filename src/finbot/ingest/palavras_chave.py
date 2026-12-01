"""Sugestão de categoria por palavras-chave (Fase 2): os casos óbvios, sem IA.

É só uma SUGESTÃO: quem define a categoria continua sendo o usuário (ver ingest/categorizar.py).
A primeira regra que casar decide, então a ordem importa:

- "UBER EATS" é entrega antes de ser corrida;
- "MERCADOLIVRE" é loja antes de ser mercado;
- "CLINICA VETERINARIA" é pet (Outros) antes de ser saúde;
- "AMAZON PRIME" é assinatura antes de ser loja.

A acurácia é medida por evals/categorizacao.py.
"""

import re
import unicodedata

_REGRAS: list[tuple[str, str]] = [
    ("Delivery", r"IFOOD|IFD\*|RAPPI|ZE DELIVERY|AIQFOME|UBER \*?EATS|DELIVERY"),
    (
        "Assinaturas",
        r"NETFLIX|SPOTIFY|AMAZON PRIME|PRIME VIDEO|DISNEY|YOUTUBE|APPLE\.COM|ICLOUD|MICROSOFT"
        r"|DROPBOX|GLOBOPLAY|\bHBO\b|DEEZER|PARAMOUNT|GOOGLE ONE|CANVA|CHATGPT|OPENAI"
        r"|AMAZON MUSIC|ASSINATURA|PREMIUM|CLUBE",
    ),
    (
        "Outros",
        r"MERCADO ?LIVRE|MERCADO ?PAGO|SHOPEE|ALIEXPRESS|AMAZON|MAGAZINE|AMERICANAS|PET\b|PETZ"
        r"|PETLOVE|COBASI|VETERINARI|TARIFA|ANUIDADE|JUROS|\bIOF\b|IPTU|IPVA|DARF|IMPOSTO"
        r"|RECEITA FEDERAL|FACULDADE|ESCOLA|CURSO|LIVRARIA|LIVROS|PAPELARIA|DOACAO",
    ),
    (
        "Transporte",
        r"UBER|\b99\s?(APP|POP|TECNOLOGIA|RIDE)|99RIDE|CABIFY|TAXI|POSTO|COMBUSTIVEL|SHELL"
        r"|IPIRANGA|PETROBRAS|BR MANIA|ESTACIONAMENTO|ESTAPAR|ZONA AZUL|PEDAGIO|SEM PARAR"
        r"|CONECTCAR|VELOE|METRO|BILHETE UNICO|ONIBUS|CPTM|OFICINA|AUTO CENTER|PNEUS"
        r"|LAVA RAPIDO",
    ),
    (
        "Restaurantes",
        r"RESTAURANTE|PIZZARIA|LANCHONETE|LANCHES|HAMBURGUERIA|BURGER|MCDONALDS|SUBWAY"
        r"|HABIBS|OUTBACK|MADERO|CAFETERIA|\bCAFE\b|COFFEE|STARBUCKS|CHURRASCARIA|SUSHI"
        r"|TEMAKERIA|BISTRO|CANTINA|SPOLETO|GIRAFFAS",
    ),
    (
        "Lazer",
        r"CINEMA|CINEMARK|CINEPOLIS|KINOPLEX|\bUCI\b|\bBAR\b|BOTECO|CHOPERIA|PETISCARIA"
        r"|INGRESSO|SYMPLA|TICKETMASTER|EVENTIM|\bSHOW\b|STEAM|PLAYSTATION|NINTENDO|XBOX"
        r"|BOOKING|HOTEL|AIRBNB|AIRLINES|LINHAS AEREAS|LATAM|\bGOL\b|PARQUE|BOLICHE"
        r"|TEATRO|MUSEU",
    ),
    (
        "Mercado",
        r"SUPERMERCADO|MERCADO|MERCADINHO|HIPER|ATACAD|ASSAI|CARREFOUR|PAO DE ACUCAR|\bEXTRA\b"
        r"|SAMS CLUB|HORTIFRUTI|QUITANDA|SACOLAO|FEIRA|ACOUGUE|CASA DE CARNES|PADARIA"
        r"|PANIFICADORA|EMPORIO|DIA BRASIL|ST MARCHE",
    ),
    (
        "Casa",
        r"CONDOMINIO|\bCOND\b|ALUGUEL|IMOBILIARIA|ENERGIA|ELETRICIDADE|\bENEL\b|CPFL|CEMIG"
        r"|\bLIGHT\b|COPEL|SABESP|COPASA|\bAGUA\b|\bGAS\b|COMGAS|ULTRAGAZ|INTERNET|FIBRA"
        r"|\bVIVO\b|CLARO|\bTIM\b|\bOI\b|LEROY|TELHA NORTE|MADEIREIRA|CONSTRUCAO|MOVEIS"
        r"|TOK STOK",
    ),
    (
        "Saúde",
        r"DROGA|FARMA|DROGASIL|\bRAIA\b|PAGUE MENOS|PANVEL|PACHECO|LABORATORIO|\bLAB\b"
        r"|DIAGNOSTICA|CLINICA|ODONTO|DENTISTA|HOSPITAL|UNIMED|\bAMIL\b|SULAMERICA|ACADEMIA"
        r"|SMART ?FIT|BLUEFIT|CONSULTORIO|MEDIC|PSICOLOG",
    ),
]
_COMPILADAS = [(cat, re.compile(padrao)) for cat, padrao in _REGRAS]
CATEGORIAS = tuple(dict.fromkeys(cat for cat, _ in _REGRAS))


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c)).upper()


def sugerir_categoria(descricao: str) -> str | None:
    """Nome da categoria sugerida, ou None se nenhuma palavra-chave casar."""
    texto = sem_acento(descricao)
    for categoria, padrao in _COMPILADAS:
        if padrao.search(texto):
            return categoria
    return None
