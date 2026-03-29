#!/usr/bin/env python3
"""
exemplo_standalone.py
─────────────────────
Valida toda a lógica de negócio do Logos Eye SEM dependências externas.
Usa dataclasses puras — substitui Pydantic apenas para este teste.

Execute: python3 examples/exemplo_standalone.py
"""
import re
import sys
import json
import unicodedata
from dataclasses import dataclass, field
from datetime import date, time
from difflib import SequenceMatcher
from enum import Enum
from typing import Optional

# ══════════════════════════════════════════════════════════════════════════════
#  PLANO DE CONTAS (inline, sem pydantic)
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Conta:
    codigo: str
    descricao: str
    tipo: str          # RECEITA | DESPESA | TRANSFERENCIA | PENDENTE_CONCILIACAO
    caixa_destino: str # CAIXA(POSTO) | BANCO | PENDENTE
    requer_justificativa: bool = False

class PC:  # PlanoDeContas compacto
    FOLGUISTAS          = Conta("2.03.02.023", "Folguistas (RH)",                "DESPESA",              "CAIXA(POSTO)")
    DIARIA_HORA_EXTRA   = Conta("2.03.02.008", "Diária / Hora Extra",            "DESPESA",              "CAIXA(POSTO)")
    TERCEIROS_SERVICOS  = Conta("2.03.01.020", "Terceiros – Serviços",           "DESPESA",              "CAIXA(POSTO)")
    WANDERSON_MOTO      = Conta("2.03.01.016", "Wanderson – Reembolso Moto",     "DESPESA",              "CAIXA(POSTO)")
    MANUTENCAO_BICO     = Conta("2.03.01.002.002","Manutenção Bico/Bomba",       "DESPESA",              "CAIXA(POSTO)")
    MOISES_PRESIDENCIA  = Conta("2.02.02",     "Moisés – Presidência (Pendente)","PENDENTE_CONCILIACAO", "PENDENTE", True)
    PAGBANK_DEBITO      = Conta("1.01.02.001", "PagBank – Débito",               "RECEITA",              "BANCO")
    PAGBANK_CREDITO     = Conta("1.01.02.002", "PagBank – Crédito",              "RECEITA",              "BANCO")
    PAGBANK_PIX         = Conta("1.01.02.003", "PagBank – PIX",                  "RECEITA",              "BANCO")
    DINHEIRO_CAIXA      = Conta("1.01.01.001", "Espécie – Caixa do Posto",       "RECEITA",              "CAIXA(POSTO)")
    VALE                = Conta("1.01.01.003", "Vale",                           "TRANSFERENCIA",        "CAIXA(POSTO)")
    SANGRIA             = Conta("1.01.01.002", "Sangria",                        "TRANSFERENCIA",        "BANCO", True)

    # Mapa texto → Conta
    MAPA: dict[str, Conta] = {}

    @classmethod
    def build(cls):
        cls.MAPA = {
            "wanderson":        cls.WANDERSON_MOTO,
            "abastecimento":    cls.WANDERSON_MOTO,
            "moises":           cls.MOISES_PRESIDENCIA,
            "moisés":           cls.MOISES_PRESIDENCIA,
            "presidencia":      cls.MOISES_PRESIDENCIA,
            "folguista":        cls.FOLGUISTAS,
            "folga":            cls.FOLGUISTAS,
            "jeymerson":        cls.DIARIA_HORA_EXTRA,
            "jeimerson":        cls.DIARIA_HORA_EXTRA,
            "leandro":          cls.DIARIA_HORA_EXTRA,
            "diaria":           cls.DIARIA_HORA_EXTRA,
            "diária":           cls.DIARIA_HORA_EXTRA,
            "hora extra":       cls.DIARIA_HORA_EXTRA,
            "lacre sa":         cls.MANUTENCAO_BICO,
            "lacre":            cls.MANUTENCAO_BICO,
            "bico":             cls.MANUTENCAO_BICO,
            "bomba":            cls.MANUTENCAO_BICO,
            "pedreiro":         cls.TERCEIROS_SERVICOS,
            "eletricista":      cls.TERCEIROS_SERVICOS,
            "terceiro":         cls.TERCEIROS_SERVICOS,
            "pospix":           cls.PAGBANK_PIX,
            "pos pix":          cls.PAGBANK_PIX,
            "pag vendas":       cls.PAGBANK_PIX,
            "pagvendas":        cls.PAGBANK_PIX,
            "mantra":           cls.PAGBANK_PIX,
            "pix":              cls.PAGBANK_PIX,
            "vale":             cls.VALE,
            "sangria":          cls.SANGRIA,
        }

    @classmethod
    def all(cls):
        return [
            cls.FOLGUISTAS, cls.DIARIA_HORA_EXTRA, cls.TERCEIROS_SERVICOS,
            cls.WANDERSON_MOTO, cls.MANUTENCAO_BICO, cls.MOISES_PRESIDENCIA,
            cls.PAGBANK_DEBITO, cls.PAGBANK_CREDITO, cls.PAGBANK_PIX,
            cls.DINHEIRO_CAIXA, cls.VALE, cls.SANGRIA,
        ]

    @classmethod
    def por_codigo(cls, codigo: str) -> Optional[Conta]:
        return next((c for c in cls.all() if c.codigo == codigo), None)


PC.build()


# ══════════════════════════════════════════════════════════════════════════════
#  REGRAS CONTEXTUAIS
# ══════════════════════════════════════════════════════════════════════════════

_REGRAS = [
    (re.compile(r"\bwanderson\b",                    re.I), PC.WANDERSON_MOTO),
    (re.compile(r"\babastec\w*\b",                   re.I), PC.WANDERSON_MOTO),
    (re.compile(r"\bmo[ií]s[eé]s?\b",               re.I), PC.MOISES_PRESIDENCIA),
    (re.compile(r"\bfolgu?ist\w*\b|\bfolg\w*\b",    re.I), PC.FOLGUISTAS),
    (re.compile(r"\bjeymerson\b|\bjeimerson\b|\bleandro\b", re.I), PC.DIARIA_HORA_EXTRA),
    (re.compile(r"\bdi[aá]ria\b|\bhora\s*extra\b",  re.I), PC.DIARIA_HORA_EXTRA),
    (re.compile(r"\blackre\s*(s\.?a\.?)?\b",         re.I), PC.MANUTENCAO_BICO),
    (re.compile(r"\bbico\b|\bbomba\b",               re.I), PC.MANUTENCAO_BICO),
    (re.compile(r"\bpedreiro\b|\beletricista\b|\bterceiro\b", re.I), PC.TERCEIROS_SERVICOS),
    (re.compile(r"\bpospix\b|\bpos\s*pix\b|\bpag\s*vendas\b|\bpagvendas\b|\bmantra\b", re.I), PC.PAGBANK_PIX),
    (re.compile(r"\bvale\b",                         re.I), PC.VALE),
    (re.compile(r"\bsangria\b",                      re.I), PC.SANGRIA),
]


# ══════════════════════════════════════════════════════════════════════════════
#  ACCOUNTING SERVICE (inline)
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class AccountingEntry:
    descricao_original: str
    valor: float
    codigo_conta: str
    descricao_conta: str
    tipo_lancamento: str
    caixa_destino: str
    confianca: float
    metodo_match: str
    requer_confirmacao: bool = False
    requer_justificativa: bool = False
    avisos: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "descricao_original": self.descricao_original,
            "valor": self.valor,
            "codigo_conta": self.codigo_conta,
            "descricao_conta": self.descricao_conta,
            "tipo_lancamento": self.tipo_lancamento,
            "caixa_destino": self.caixa_destino,
            "confianca": round(self.confianca, 2),
            "metodo_match": self.metodo_match,
            "requer_confirmacao": self.requer_confirmacao,
            "requer_justificativa": self.requer_justificativa,
            "avisos": self.avisos,
        }


def _norm(texto: str) -> str:
    t = texto.lower().strip()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def classificar(texto: str, valor: float) -> AccountingEntry:
    tn = _norm(texto)

    # Camada 1: Regras contextuais
    for padrao, conta in _REGRAS:
        if padrao.search(tn):
            return AccountingEntry(
                descricao_original=texto, valor=valor,
                codigo_conta=conta.codigo, descricao_conta=conta.descricao,
                tipo_lancamento=conta.tipo, caixa_destino=conta.caixa_destino,
                confianca=0.95, metodo_match="contextual",
                requer_justificativa=conta.requer_justificativa,
            )

    # Camada 2: Match exato no mapa
    for chave, conta in PC.MAPA.items():
        if chave in tn:
            return AccountingEntry(
                descricao_original=texto, valor=valor,
                codigo_conta=conta.codigo, descricao_conta=conta.descricao,
                tipo_lancamento=conta.tipo, caixa_destino=conta.caixa_destino,
                confianca=0.93, metodo_match="exato",
                requer_justificativa=conta.requer_justificativa,
            )

    # Camada 3: Fuzzy
    melhor_score, melhor_conta = 0.0, None
    for chave, conta in PC.MAPA.items():
        s = _sim(tn, chave)
        if s > melhor_score:
            melhor_score, melhor_conta = s, conta
    if melhor_score >= 0.70 and melhor_conta:
        return AccountingEntry(
            descricao_original=texto, valor=valor,
            codigo_conta=melhor_conta.codigo, descricao_conta=melhor_conta.descricao,
            tipo_lancamento=melhor_conta.tipo, caixa_destino=melhor_conta.caixa_destino,
            confianca=melhor_score * 0.9, metodo_match="fuzzy",
            requer_justificativa=melhor_conta.requer_justificativa,
        )

    # Fallback
    return AccountingEntry(
        descricao_original=texto, valor=valor,
        codigo_conta="NAO_CLASSIFICADO", descricao_conta="Revisar manualmente",
        tipo_lancamento="DESPESA", caixa_destino="CAIXA(POSTO)",
        confianca=0.0, metodo_match="nao_classificado",
        requer_confirmacao=True, avisos=[f"Sem match: '{texto}'"],
    )


# ══════════════════════════════════════════════════════════════════════════════
#  EXTRACTION SERVICE (inline simplificado)
# ══════════════════════════════════════════════════════════════════════════════

RE_VALOR_EX     = re.compile(r"R?\$?\s*(\d{1,6}[.,]\d{2})", re.I)
RE_DATA_EX      = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")
RE_TV           = re.compile(r"\btotal\s*vend\w*\b", re.I)
RE_TP           = re.compile(r"\btotal\s*prest\w*|\btotal\s*apurado\b", re.I)
RE_RESP         = re.compile(r"\b(responsav\w*|frentista|operador)\s*:?\s*(.+)", re.I)
RE_PIX_MAN      = re.compile(r"\b(pospix|pos\s*pix|pag\s*vendas|pagvendas|mantra)\b", re.I)
RE_CARTAO       = re.compile(r"\bcart[aã]o\b|\bpos\b|\bdeb\w*|\bcred\w*|\bpagbank\b", re.I)
RE_MOEDA        = re.compile(r"\bmoedas?\b", re.I)
RE_VALE_EX      = re.compile(r"\bvale\b", re.I)
RE_DINHEIRO     = re.compile(r"\bdinheiro\b|\bespecie\b|espécie\b", re.I)
RE_CABECALHO    = re.compile(r"^(data|turno|posto|descri|item|operador|caixa\s*geral)\b", re.I)

def extrair_valor(linha: str) -> Optional[float]:
    m = RE_VALOR_EX.search(linha)
    return round(float(m.group(1).replace(",",".")), 2) if m else None

@dataclass
class FC:  # FechamentoCaixa simplificado
    responsavel: Optional[str] = None
    data: Optional[date] = None
    total_vendas: Optional[float] = None
    total_prestado: Optional[float] = None
    notas: list = field(default_factory=list)   # (descricao, valor)
    cartoes: list = field(default_factory=list) # (descricao, valor, modalidade)
    especie: float = 0.0
    moedas: float = 0.0
    vales: float = 0.0

def extrair(texto: str) -> FC:
    fc = FC()
    for linha in re.split(r"[\n\r;|]+", texto):
        ln = linha.strip()
        if not ln or RE_CABECALHO.match(ln):
            # Tenta cabeçalho
            m = RE_RESP.match(ln)
            if m and not fc.responsavel:
                fc.responsavel = m.group(2).strip()
            if not fc.data:
                dm = RE_DATA_EX.search(ln)
                if dm:
                    try:
                        d,mo,a = int(dm.group(1)),int(dm.group(2)),int(dm.group(3))
                        fc.data = date(a+2000 if a<100 else a, mo, d)
                    except: pass
            if RE_TV.search(ln):
                v = extrair_valor(ln)
                if v: fc.total_vendas = v
            if RE_TP.search(ln):
                v = extrair_valor(ln)
                if v: fc.total_prestado = v
            continue

        v = extrair_valor(ln)
        if RE_TV.search(ln):
            if v: fc.total_vendas = v
        elif RE_TP.search(ln):
            if v: fc.total_prestado = v
        elif RE_RESP.match(ln):
            m = RE_RESP.match(ln)
            if m and not fc.responsavel: fc.responsavel = m.group(2).strip()
        elif RE_PIX_MAN.search(ln):
            if v: fc.cartoes.append((ln, v, "PIX"))
        elif RE_CARTAO.search(ln):
            if v:
                mod = "DEBITO" if re.search(r"\bdeb\w*\b", ln, re.I) else "CREDITO"
                fc.cartoes.append((ln, v, mod))
        elif RE_MOEDA.search(ln):
            if v: fc.moedas += v
        elif RE_VALE_EX.search(ln):
            if v:
                fc.vales += v
                fc.notas.append((ln, v))
        elif RE_DINHEIRO.search(ln):
            if v: fc.especie += v
        elif v:
            fc.notas.append((ln, v))
        else:
            # Sem valor — tenta responsável
            if not fc.responsavel:
                m = RE_RESP.match(ln)
                if m: fc.responsavel = m.group(2).strip()
    return fc


# ══════════════════════════════════════════════════════════════════════════════
#  AUDIT SERVICE (inline)
# ══════════════════════════════════════════════════════════════════════════════

THRESHOLD = 10.0

def conferir(total_vendas: float, entradas: list[AccountingEntry],
             especie: float, moedas: float, cartoes_val: float,
             pix_val: float, vales: float, session_id: str = ""):
    soma = round(especie + moedas + cartoes_val + pix_val + vales, 2)
    diff = round(soma - total_vendas, 2)
    critico = abs(diff) > THRESHOLD
    tipo = "SOBRA" if diff > 0 else "FALTA" if diff < 0 else "OK"
    situacao = "ALERTA_CRITICO" if critico else tipo

    msg_bot = None
    if critico:
        t = "SOBRA" if diff > 0 else "FALTA"
        msg_bot = (
            f"🚨 *ALERTA DE CAIXA — {t} DE R$ {abs(diff):.2f}*\n\n"
            f"  Dinheiro:  R$ {especie:.2f}\n"
            f"  Moedas:    R$ {moedas:.2f}\n"
            f"  Cartões:   R$ {cartoes_val:.2f}\n"
            f"  PIX:       R$ {pix_val:.2f}\n"
            f"  Vales:     R$ {vales:.2f}\n"
            f"  ─────────────────\n"
            f"  *PRESTADO: R$ {soma:.2f}*\n"
            f"  *VENDAS:   R$ {total_vendas:.2f}*\n"
            f"  *DIFERENÇA: R$ {diff:+.2f}*\n\n"
            f"❓ Por que {'sobra' if diff>0 else 'falta'} R$ {abs(diff):.2f}?"
        )
    return {
        "situacao": situacao,
        "diferenca": diff,
        "soma_prestado": soma,
        "total_vendas": total_vendas,
        "is_critico": critico,
        "mensagem_bot": msg_bot,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  AUTOMATION SERVICE (inline)
# ══════════════════════════════════════════════════════════════════════════════

_seq: dict[str, int] = {}

def gerar_autorizacao(data: date, session_id: str) -> str:
    n = _seq.get(session_id, 1)
    _seq[session_id] = n + 1
    return data.strftime("%d%m%Y") + f"{n:02d}"

def montar_card_erp(entry: AccountingEntry, data: date, session_id: str) -> dict:
    return {
        "CLIENTE": 1,
        "ADQUIRENTE": "PAGBANK",
        "BANDEIRA": "PIX" if "PIX" in entry.codigo_conta else "DESCONHECIDA",
        "MODALIDADE": "PIX" if entry.codigo_conta == "1.01.02.003"
                      else "DEBITO" if entry.codigo_conta == "1.01.02.001"
                      else "CREDITO_1X",
        "VALOR": entry.valor,
        "DATA": data.strftime("%d/%m/%Y"),
        "HORARIO": "14:59:59",
        "AUTORIZACAO": gerar_autorizacao(data, session_id),
        "CODIGO_CONTA": entry.codigo_conta,
        "_descricao_original": entry.descricao_original,
        "_confianca_ocr": entry.confianca,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  EXECUÇÃO DOS TESTES
# ══════════════════════════════════════════════════════════════════════════════

SEP = "═" * 62
def T(s): print(f"\n{SEP}\n  {s}\n{SEP}")
def OK(l, v): print(f"  ✅  {l}: {v}")
def WA(l, v): print(f"  ⚠️   {l}: {v}")
def ER(l, v): print(f"  ❌  {l}: {v}")


# ── TESTE 1: Classificação unitária ──────────────────────────────────────────

T("TESTE 1 — classificar_texto (casos unitários)")

CASOS = [
    ("Wanderson 20,00",          20.00,  "2.03.01.016"),
    ("Folguista Pedro 50,00",    50.00,  "2.03.02.023"),
    ("Jeymerson 80,00",          80.00,  "2.03.02.008"),
    ("Leandro hora extra 60,00", 60.00,  "2.03.02.008"),
    ("Lacre SA 35,00",           35.00,  "2.03.01.002.002"),
    ("Lacre sa bomba 3 35,00",   35.00,  "2.03.01.002.002"),
    ("Moises adiantamento 200",  200.00, "2.02.02"),
    ("PosPix 1500,00",          1500.00, "1.01.02.003"),
    ("PAG VENDAS 800,00",        800.00, "1.01.02.003"),
    ("MANTRA 320,00",            320.00, "1.01.02.003"),
    ("Pedreiro conserto 90,00",   90.00, "2.03.01.020"),
    ("Vale João 30,00",           30.00, "1.01.01.003"),
]

resultados = []
for texto, valor, esperado in CASOS:
    e = classificar(texto, valor)
    ok = e.codigo_conta == esperado
    resultados.append(ok)
    fn = OK if ok else ER
    fn(f"'{texto}'",
       f"→ {e.codigo_conta}  ({e.descricao_conta}) "
       f"[conf={e.confianca:.2f}, método={e.metodo_match}]")


# ── TESTE 2: Pipeline completo ────────────────────────────────────────────────

T("TESTE 2 — Pipeline completo com OCR simulado")

TEXTO_OCR = """
Responsavel: Carlos
Data: 28/03/2026
Total Vendas: 5200,00

PosPix 1500,00
PAG VENDAS 800,00
Cartão Débito Visa 650,00
Cartão Crédito Master 420,00
Dinheiro 1100,00
Moedas 45,00
Wanderson abastecimento 20,00
Folguista Pedro 50,00
Jeymerson dia 80,00
Lacre SA bomba 3 35,00
Moises adiantamento 200,00
Vale João 30,00
Total Prestado 4900,00
"""

fc = extrair(TEXTO_OCR)
OK("Responsável",    fc.responsavel or "NÃO ENCONTRADO")
OK("Data",           fc.data or "NÃO ENCONTRADO")
OK("Total Vendas",   f"R$ {fc.total_vendas:.2f}" if fc.total_vendas else "?")
OK("Total Prestado", f"R$ {fc.total_prestado:.2f}" if fc.total_prestado else "calculado")
OK("Notas/Despesas", f"{len(fc.notas)} entradas")
OK("Cartões/PIX",    f"{len(fc.cartoes)} entradas")
OK("Espécie",        f"R$ {fc.especie:.2f}")
OK("Moedas",         f"R$ {fc.moedas:.2f}")
OK("Vales",          f"R$ {fc.vales:.2f}")

print("\n  [Classificação das entradas]")
SESSION = "SESS_001"
DATA_REF = fc.data or date(2026, 3, 28)
todas_entradas = []
cartoes_val = pix_val = 0.0

for desc, val in fc.notas:
    e = classificar(desc, val)
    todas_entradas.append(e)
    print(f"    {e.codigo_conta}  R${val:.2f}  '{desc[:35]}...' [{e.metodo_match}]"
          if len(desc) > 35 else
          f"    {e.codigo_conta}  R${val:.2f}  '{desc}' [{e.metodo_match}]")

for desc, val, mod in fc.cartoes:
    cod = "1.01.02.003" if mod == "PIX" else "1.01.02.001" if mod == "DEBITO" else "1.01.02.002"
    e = AccountingEntry(desc, val, cod, "PagBank", "RECEITA", "BANCO", 0.9, "regra_cartao")
    todas_entradas.append(e)
    if cod == "1.01.02.003": pix_val += val
    else: cartoes_val += val
    print(f"    {cod}  R${val:.2f}  '{desc[:35]}' [regra_cartao:{mod}]")

print("\n  [Auditoria]")
res_aud = conferir(
    total_vendas=fc.total_vendas or 0,
    entradas=todas_entradas,
    especie=fc.especie,
    moedas=fc.moedas,
    cartoes_val=cartoes_val,
    pix_val=pix_val,
    vales=fc.vales,
    session_id=SESSION,
)
ic = "🚨" if res_aud["is_critico"] else ("⚠️" if res_aud["situacao"] != "OK" else "✅")
print(f"  {ic}  Situação: {res_aud['situacao']}")
OK("Diferença",      f"R$ {res_aud['diferenca']:+.2f}")
OK("Soma prestado",  f"R$ {res_aud['soma_prestado']:.2f}")
OK("Total vendas",   f"R$ {res_aud['total_vendas']:.2f}")

print("\n  [Automação ERP — cards]")
_seq.clear()
for e in todas_entradas:
    if e.codigo_conta in ("1.01.02.001","1.01.02.002","1.01.02.003"):
        card = montar_card_erp(e, DATA_REF, SESSION)
        print(f"    AUTH={card['AUTORIZACAO']}  {card['MODALIDADE']}  "
              f"R${card['VALOR']:.2f}  {card['HORARIO']}")


# ── TESTE 3: Alerta Crítico ────────────────────────────────────────────────────

T("TESTE 3 — Alerta Crítico (falta R$ 50)")

res3 = conferir(
    total_vendas=1000.0,
    entradas=[],
    especie=500.0, moedas=0.0, cartoes_val=0.0, pix_val=450.0, vales=0.0,
    session_id="SESS_DIV",
)
OK("Situação",   res3["situacao"])
OK("Diferença",  f"R$ {res3['diferenca']:+.2f}")
OK("É crítico?", res3["is_critico"])
if res3["mensagem_bot"]:
    print("\n  📱 MENSAGEM PARA O FRENTISTA (Telegram):")
    for linha in res3["mensagem_bot"].split("\n"):
        print(f"     {linha}")


# ── JSON FINAL — 'Wanderson 20,00' ───────────────────────────────────────────

T("JSON FINAL — 'Wanderson 20,00'")

entry_w = classificar("Wanderson 20,00", 20.00)
print(json.dumps(entry_w.to_dict(), ensure_ascii=False, indent=2))


# ── SUMÁRIO ───────────────────────────────────────────────────────────────────

T("SUMÁRIO")
corretos = sum(resultados)
total = len(resultados)
print(f"\n  Testes unitários: {corretos}/{total} ✅")

nao_class = [e for e in todas_entradas if e.codigo_conta == "NAO_CLASSIFICADO"]
if nao_class:
    for e in nao_class:
        ER("Não classificado", e.descricao_original)
else:
    OK("Cobertura", "100% das entradas classificadas")

if corretos == total:
    print("\n  ✅  TODOS OS TESTES PASSARAM\n")
else:
    falhos = [CASOS[i] for i,ok in enumerate(resultados) if not ok]
    print(f"\n  ❌  {len(falhos)} FALHA(S):")
    for f in falhos:
        e = classificar(f[0], f[1])
        ER(f"'{f[0]}'", f"esperado {f[2]}, obtido {e.codigo_conta}")
    print()
print(SEP)
