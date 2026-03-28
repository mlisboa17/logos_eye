# services/gateway_selector.py
"""
GatewaySelector — Resolução de Ref oficial por bandeira/gateway.

Tabela de Refs baseada na nomenclatura oficial do sistema ERP do Grupo Lisboa:

  Ref 008 → American Express (Amex)
  Ref 009 → Diners Club
  Ref 014 → POS PAGPIX  (PIX via POS PagBank)
  Ref 020 → PIX PAGBANK (PIX digital PagBank)
  Ref 022 → PREMMIA CRÉDITO
  Ref 023 → PREMMIA PIX
  Ref 024 → PREMMIA VALE
  Ref 025 → PREMMIA CARTEIRA DIGITAL
  Ref 026 → PREMMIA MERCADO PAGO
  Ref 027 → PREMMIA DÉBITO
  Ref 028 → PREMMIA VOUCHER
  Ref 029 → PREMMIA FIDELIDADE (genérico)
  Ref 031 → Visa Electron (débito)
  Ref 032 → Hipercard
  Ref 033 → Mastercard
  Ref 034 → Maestro (débito Mastercard)
  Ref 035 → Visa Crédito
  Ref 036 → Elo Débito
  Ref 037 → Elo Crédito

Lógica de prioridade (igual ao card_entry.py):
  1. PREMMIA  → Refs 022-029
  2. PIX      → Refs 014 / 020
  3. PagBank  → Refs 031-037 / 008 / 009
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


# ─── Enums ────────────────────────────────────────────────────────────────────

class GatewayFamilia(str, Enum):
    PREMMIA  = "PREMMIA"
    PIX      = "PIX"
    PAGBANK  = "PAGBANK"
    DESCONHECIDO = "DESCONHECIDO"


# ─── Mapeamento oficial Ref → código de conta ────────────────────────────────

# Ref → (descricao_oficial, codigo_conta, familia)
_REF_TABLE: dict[str, tuple[str, str, GatewayFamilia]] = {
    # ── AMEX / Diners (PagBank convencional) ──
    "008": ("American Express",        "1.01.03", GatewayFamilia.PAGBANK),
    "009": ("Diners Club",             "1.01.03", GatewayFamilia.PAGBANK),
    # ── PIX ───────────────────────────────────
    "014": ("POS PAGPIX",              "1.04",    GatewayFamilia.PIX),
    "020": ("PIX PAGBANK",             "1.04",    GatewayFamilia.PIX),
    # ── PREMMIA ───────────────────────────────
    "022": ("PREMMIA CRÉDITO",         "1.05",    GatewayFamilia.PREMMIA),
    "023": ("PREMMIA PIX",             "1.05",    GatewayFamilia.PREMMIA),
    "024": ("PREMMIA VALE",            "1.05",    GatewayFamilia.PREMMIA),
    "025": ("PREMMIA CARTEIRA DIGITAL","1.05",    GatewayFamilia.PREMMIA),
    "026": ("PREMMIA MERCADO PAGO",    "1.05",    GatewayFamilia.PREMMIA),
    "027": ("PREMMIA DÉBITO",          "1.05",    GatewayFamilia.PREMMIA),
    "028": ("PREMMIA VOUCHER",         "1.05",    GatewayFamilia.PREMMIA),
    "029": ("PREMMIA FIDELIDADE",      "1.05",    GatewayFamilia.PREMMIA),
    # ── PagBank convencional ──────────────────
    "031": ("Visa Electron",           "1.01.03", GatewayFamilia.PAGBANK),
    "032": ("Hipercard",               "1.01.03", GatewayFamilia.PAGBANK),
    "033": ("Mastercard",              "1.01.03", GatewayFamilia.PAGBANK),
    "034": ("Maestro",                 "1.01.03", GatewayFamilia.PAGBANK),
    "035": ("Visa Crédito",            "1.01.03", GatewayFamilia.PAGBANK),
    "036": ("Elo Débito",              "1.01.03", GatewayFamilia.PAGBANK),
    "037": ("Elo Crédito",             "1.01.03", GatewayFamilia.PAGBANK),
}

# Mapeamento inverso: padrão textual → Ref
_TEXTO_PARA_REF: list[tuple[re.Pattern, str]] = [
    # ── PREMMIA (mais específico, primeiro) ──
    (re.compile(r"\bpremmi[ao]?\s*cr[eé]dito\b",          re.I), "022"),
    (re.compile(r"\bpremmi[ao]?\s*pix\b",                  re.I), "023"),
    (re.compile(r"\bpremmi[ao]?\s*vale\b",                 re.I), "024"),
    (re.compile(r"\bpremmi[ao]?\s*carteira\b",             re.I), "025"),
    (re.compile(r"\bpremmi[ao]?\s*mercado\s*pago\b",       re.I), "026"),
    (re.compile(r"\bpremmi[ao]?\s*d[eé]bito\b",           re.I), "027"),
    (re.compile(r"\bpremmi[ao]?\s*voucher\b",              re.I), "028"),
    (re.compile(r"\bpremmi[ao]?\b",                        re.I), "029"),  # genérico
    # ── PIX ──────────────────────────────────
    (re.compile(r"\bpos\s*pagpix\b|\bpospix\b",            re.I), "014"),
    (re.compile(r"\bpix\s*pagbank\b|\bpag\s*pix\b",        re.I), "020"),
    (re.compile(r"\bpag\s*vendas\b|\bmantra\b|\bpix\b",    re.I), "014"),  # fallback PIX
    # ── PagBank convencional ─────────────────
    (re.compile(r"\bvisa\s*electron\b",                    re.I), "031"),
    (re.compile(r"\bhiper\s*card\b|\bhipercard\b",         re.I), "032"),
    (re.compile(r"\bmastercard\b|\bmaster\b",              re.I), "033"),
    (re.compile(r"\bmaestro\b",                            re.I), "034"),
    (re.compile(r"\bvisa\b",                               re.I), "035"),
    (re.compile(r"\belo\s*d[eé]bito\b",                   re.I), "036"),
    (re.compile(r"\belo\b",                                re.I), "037"),
    (re.compile(r"\bamex\b|\bamerican\s*express\b",        re.I), "008"),
    (re.compile(r"\bdiners\b",                             re.I), "009"),
]


# ─── Resultado ────────────────────────────────────────────────────────────────

@dataclass
class ResolucaoRef:
    ref: str
    descricao_oficial: str
    codigo_conta: str
    familia: GatewayFamilia
    confianca: float        # 1.0 = exato, 0.7 = fallback
    texto_original: str


# ─── Serviço ──────────────────────────────────────────────────────────────────

class GatewaySelector:
    """
    Resolve o Ref oficial e o código de conta a partir de:
      - Número de Ref direto ("033")
      - Texto livre do OCR ("Mastercard 150,00")
      - Bandeira + modalidade ("visa", "credito")
    """

    # ── Por Ref direto ────────────────────────────────────────────────────────

    @staticmethod
    def por_ref(ref: str) -> Optional[ResolucaoRef]:
        """Lookup exato pelo número de Ref (string '008'..'037')."""
        ref = ref.strip().zfill(3)
        entry = _REF_TABLE.get(ref)
        if not entry:
            return None
        descricao, conta, familia = entry
        return ResolucaoRef(
            ref=ref,
            descricao_oficial=descricao,
            codigo_conta=conta,
            familia=familia,
            confianca=1.0,
            texto_original=ref,
        )

    # ── Por texto livre ───────────────────────────────────────────────────────

    @classmethod
    def por_texto(cls, texto: str) -> ResolucaoRef:
        """
        Tenta casar o texto com os padrões na ordem de prioridade.
        Nunca retorna None — fallback para Ref 033 (Mastercard genérico)
        com confiança 0.3.
        """
        for pattern, ref in _TEXTO_PARA_REF:
            if pattern.search(texto):
                descricao, conta, familia = _REF_TABLE[ref]
                return ResolucaoRef(
                    ref=ref,
                    descricao_oficial=descricao,
                    codigo_conta=conta,
                    familia=familia,
                    confianca=1.0 if familia == GatewayFamilia.PREMMIA else 0.85,
                    texto_original=texto,
                )

        # Fallback: Mastercard genérico
        descricao, conta, familia = _REF_TABLE["033"]
        return ResolucaoRef(
            ref="033",
            descricao_oficial=descricao,
            codigo_conta=conta,
            familia=familia,
            confianca=0.30,
            texto_original=texto,
        )

    # ── Conveniência: identifica família ─────────────────────────────────────

    @classmethod
    def familia_de(cls, texto: str) -> GatewayFamilia:
        return cls.por_texto(texto).familia

    # ── Lista de Refs por família ─────────────────────────────────────────────

    @staticmethod
    def refs_da_familia(familia: GatewayFamilia) -> list[str]:
        return [ref for ref, (_, _, f) in _REF_TABLE.items() if f == familia]

    # ── Tabela completa (para debug / admin) ─────────────────────────────────

    @staticmethod
    def tabela_completa() -> list[dict]:
        return [
            {
                "ref": ref,
                "descricao": desc,
                "codigo_conta": conta,
                "familia": familia.value,
            }
            for ref, (desc, conta, familia) in sorted(_REF_TABLE.items())
        ]
