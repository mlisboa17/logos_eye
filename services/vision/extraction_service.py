# services/vision/extraction_service.py
"""
ExtractionService — Extrai os campos estruturados de um fechamento de caixa.

Campos alvo:
  - responsavel   : nome do frentista responsável
  - data          : data do fechamento
  - total_vendas  : total de vendas do sistema
  - total_prestado: total prestado em espécie/cartão
  - notas         : lista de NotaFechamento (despesas, saídas, vales)
  - cartoes       : lista de EntradaCartao (POS + termos especiais)
  - pix           : lista de EntradaPix
  - especie       : dinheiro + moedas

Termos especiais tratados como Cartão/PIX:
  PosPix, POS PIX, PAG VENDAS, PAGVENDAS, MANTRA → PIX
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from datetime import date, time
from typing import Optional

from core.logging import get_logger

logger = get_logger(__name__)


# ─── Padrões Regex ────────────────────────────────────────────────────────────

RE_VALOR = re.compile(r"R?\$?\s*(\d{1,6}[.,]\d{2})", re.IGNORECASE)
RE_DATA = re.compile(
    r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b"
)
RE_HORA = re.compile(r"\b(\d{1,2})[h:](\d{2})(?::(\d{2}))?\b", re.IGNORECASE)
RE_SEPARADOR_LINHA = re.compile(r"[\n\r;|]+")

# Palavras-chave de cabeçalho (não são despesas)
CABECALHO_SKIP = re.compile(
    r"^(data|fechamento|turno|posto|total\s*vend|total\s*prest|"
    r"descri[çc][aã]o|item|responsav|frentist|operador|caixa\s*geral)",
    re.IGNORECASE,
)

# Termos que indicam PIX manual (entrada)
TERMOS_PIX_MANUAL = re.compile(
    r"\b(pospix|pos\s*pix|pag\s*vendas|pagvendas|mantra)\b",
    re.IGNORECASE,
)

# Termos de cartão genérico
TERMOS_CARTAO = re.compile(
    r"\b(cart[aã]o|maquininha|pos\b|pagbank|credito|debito|cr[eé]d|d[eé]b)\b",
    re.IGNORECASE,
)

# Palavras-chave que indicam Total Vendas
TERMOS_TOTAL_VENDAS = re.compile(
    r"\b(total\s*vend|total\s*vendas|venda\s*total|ttl\s*vend)\b",
    re.IGNORECASE,
)

# Palavras-chave que indicam Total Prestado
TERMOS_TOTAL_PRESTADO = re.compile(
    r"\b(total\s*prest|prestado|total\s*apurado|apurado|ttl\s*prest)\b",
    re.IGNORECASE,
)

# Responsável
TERMOS_RESPONSAVEL = re.compile(
    r"\b(respons[aá]vel|frentista|operador|nome)\s*[:\-]?\s*(.+)",
    re.IGNORECASE,
)

# Moedas
TERMOS_MOEDA = re.compile(r"\b(moedas?|coins?)\b", re.IGNORECASE)

# Vale
TERMOS_VALE = re.compile(r"\b(vale|desconto\s*folha)\b", re.IGNORECASE)


# ─── Modelos de Saída ─────────────────────────────────────────────────────────

@dataclass
class NotaFechamento:
    """Linha de despesa/saída extraída do fechamento."""
    descricao: str
    valor: float
    linha_original: str
    tipo: str = "DESPESA"          # DESPESA | VALE | SANGRIA | INDEFINIDO
    confianca: float = 1.0


@dataclass
class EntradaCartao:
    """Entrada de cartão POS ou termo especial mapeado como cartão."""
    descricao: str
    valor: float
    modalidade: str = "INDEFINIDA"  # DEBITO | CREDITO | PIX | INDEFINIDA
    bandeira: str = "DESCONHECIDA"
    linha_original: str = ""
    confianca: float = 1.0
    is_pix_manual: bool = False     # True para PosPix, PAG VENDAS, MANTRA


@dataclass
class FechamentoCaixa:
    """
    Estrutura completa de um fechamento extraído.
    Produzida pelo ExtractionService e consumida pelo AccountingService.
    """
    responsavel: Optional[str] = None
    data: Optional[date] = None
    total_vendas: Optional[float] = None
    total_prestado: Optional[float] = None

    notas: list[NotaFechamento] = field(default_factory=list)
    cartoes: list[EntradaCartao] = field(default_factory=list)
    especie_dinheiro: float = 0.0
    especie_moedas: float = 0.0
    vales: float = 0.0

    texto_bruto: str = ""
    avisos_extracao: list[str] = field(default_factory=list)

    @property
    def total_especie(self) -> float:
        return round(self.especie_dinheiro + self.especie_moedas, 2)

    @property
    def total_cartoes(self) -> float:
        return round(sum(c.valor for c in self.cartoes), 2)

    @property
    def soma_prestado(self) -> float:
        """Total calculado = espécie + cartões + vales."""
        return round(self.total_especie + self.total_cartoes + self.vales, 2)


# ─── Serviço ──────────────────────────────────────────────────────────────────

class ExtractionService:
    """
    Extrai campos estruturados do texto bruto produzido pelo OCR.
    Não depende de OCR engine — recebe o texto já extraído.
    """

    def extrair(self, texto_ocr: str) -> FechamentoCaixa:
        """
        Ponto de entrada principal.
        Recebe o texto cru do OCR e retorna um FechamentoCaixa estruturado.
        """
        fc = FechamentoCaixa(texto_bruto=texto_ocr)
        linhas = self._split_linhas(texto_ocr)

        for linha in linhas:
            linha_clean = linha.strip()
            if not linha_clean:
                continue
            if CABECALHO_SKIP.match(linha_clean):
                self._tentar_cabecalho(fc, linha_clean)
                continue

            self._processar_linha(fc, linha_clean)

        self._pos_processar(fc)
        logger.debug(
            "[Extraction] responsavel=%s data=%s total_vendas=%s "
            "notas=%d cartoes=%d especie=%.2f",
            fc.responsavel, fc.data, fc.total_vendas,
            len(fc.notas), len(fc.cartoes), fc.total_especie,
        )
        return fc

    # ── Linhas ────────────────────────────────────────────────────────────────

    def _processar_linha(self, fc: FechamentoCaixa, linha: str) -> None:
        valor = self._extrair_valor(linha)

        # ── Total Vendas ──
        if TERMOS_TOTAL_VENDAS.search(linha):
            if valor is not None:
                fc.total_vendas = valor
            return

        # ── Total Prestado ──
        if TERMOS_TOTAL_PRESTADO.search(linha):
            if valor is not None:
                fc.total_prestado = valor
            return

        # ── Termos PIX manual (PosPix, PAG VENDAS, MANTRA) ──
        if TERMOS_PIX_MANUAL.search(linha):
            if valor is not None:
                fc.cartoes.append(EntradaCartao(
                    descricao=linha,
                    valor=valor,
                    modalidade="PIX",
                    bandeira="PIX",
                    linha_original=linha,
                    is_pix_manual=True,
                    confianca=0.90,
                ))
            else:
                fc.avisos_extracao.append(f"PIX manual sem valor: '{linha}'")
            return

        # ── Cartão genérico ──
        if TERMOS_CARTAO.search(linha):
            if valor is not None:
                modalidade = self._detectar_modalidade(linha)
                bandeira = self._detectar_bandeira(linha)
                fc.cartoes.append(EntradaCartao(
                    descricao=linha,
                    valor=valor,
                    modalidade=modalidade,
                    bandeira=bandeira,
                    linha_original=linha,
                ))
            return

        # ── Moedas ──
        if TERMOS_MOEDA.search(linha):
            if valor is not None:
                fc.especie_moedas += valor
            return

        # ── Vale ──
        if TERMOS_VALE.search(linha):
            if valor is not None:
                fc.vales += valor
                fc.notas.append(NotaFechamento(
                    descricao=linha, valor=valor,
                    linha_original=linha, tipo="VALE",
                ))
            return

        # ── Nota/Despesa genérica ──
        if valor is not None:
            tipo = "DESPESA"
            fc.notas.append(NotaFechamento(
                descricao=linha, valor=valor,
                linha_original=linha, tipo=tipo,
            ))
        # Linhas sem valor são ignoradas silenciosamente

    def _tentar_cabecalho(self, fc: FechamentoCaixa, linha: str) -> None:
        """Tenta extrair responsável e data de linhas de cabeçalho."""
        # Responsável
        m = TERMOS_RESPONSAVEL.match(linha)
        if m and not fc.responsavel:
            fc.responsavel = m.group(2).strip()
            return

        # Total Vendas no cabeçalho
        if TERMOS_TOTAL_VENDAS.search(linha):
            v = self._extrair_valor(linha)
            if v:
                fc.total_vendas = v
            return

        # Total Prestado no cabeçalho
        if TERMOS_TOTAL_PRESTADO.search(linha):
            v = self._extrair_valor(linha)
            if v:
                fc.total_prestado = v
            return

        # Data
        if not fc.data:
            fc.data = self._extrair_data(linha)

    # ── Pós-processamento ─────────────────────────────────────────────────────

    def _pos_processar(self, fc: FechamentoCaixa) -> None:
        """
        Regras finais:
        - Se não encontrou total_prestado, calcula a partir das entradas.
        - Dinheiro = soma de notas sem classificação + total_especie já setado.
        """
        if fc.total_prestado is None and (fc.total_cartoes > 0 or fc.total_especie > 0):
            fc.total_prestado = fc.soma_prestado
            fc.avisos_extracao.append(
                "total_prestado não encontrado — calculado a partir das entradas."
            )

        # Consistência: responsável não encontrado → avisa
        if not fc.responsavel:
            fc.avisos_extracao.append("Responsável não identificado no texto.")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _split_linhas(texto: str) -> list[str]:
        return RE_SEPARADOR_LINHA.split(texto)

    @staticmethod
    def _extrair_valor(texto: str) -> Optional[float]:
        m = RE_VALOR.search(texto)
        if not m:
            return None
        try:
            return round(float(m.group(1).replace(",", ".")), 2)
        except ValueError:
            return None

    @staticmethod
    def _extrair_data(texto: str) -> Optional[date]:
        m = RE_DATA.search(texto)
        if not m:
            return None
        try:
            d, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if a < 100:
                a += 2000
            return date(a, mo, d)
        except ValueError:
            return None

    @staticmethod
    def _detectar_modalidade(texto: str) -> str:
        t = texto.upper()
        if re.search(r"\bD[EÉ]B(ITO)?\b|\bD\b", t):
            return "DEBITO"
        if re.search(r"\bPIX\b", t):
            return "PIX"
        if re.search(r"\bCR[EÉ]D(ITO)?\b|\bC\b(?!\d)", t):
            return "CREDITO"
        return "INDEFINIDA"

    @staticmethod
    def _detectar_bandeira(texto: str) -> str:
        t = texto.upper()
        if "VISA" in t:
            return "VISA"
        if re.search(r"MASTER(CARD)?|MC\b", t):
            return "MASTERCARD"
        if "ELO" in t:
            return "ELO"
        if re.search(r"AMEX|AMERICAN", t):
            return "AMEX"
        if "HIPER" in t:
            return "HIPERCARD"
        if "PIX" in t:
            return "PIX"
        return "DESCONHECIDA"
