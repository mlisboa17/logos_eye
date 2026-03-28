# services/accounting_service.py
"""
AccountingService — Mapeamento Semântico multi-tenant.

Assinatura principal:
  classify_entry(text_input: str, valor: float, company_id: str) → AccountingEntry

Matriz de Cartões (prioridade decrescente):
  1. PREMMIA          → 1.05  (fidelidade, qualquer bandeira)
  2. PIX / PAGPIX     → 1.04
  3. VISA/MASTER/ELO/MAESTRO → 1.01.03 (PAGBANK)

NOMES DE FUNCIONÁRIOS:
  NEUTRO — Nenhuma associação nome→conta está hardcoded aqui.
  O sistema aprende durante o MODO_CALIBRACAO com o Usuário Master.
  Toda regra por nome é construída dinamicamente via DecisionMemory.

Estratégia em 4 camadas (Layer 2 contextual por nome removida):
  1. Matriz de cartões (PREMMIA > PIX > PagBank)
  2. Plano de contas customizado da empresa (company_id) + serviços genéricos
  3. DecisionMemory (aprendizado de correções validado pelo Master)
  4. Fuzzy matching
"""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from typing import Optional

from core.logging import get_logger
from models.accounts import AccountCode, PlanoDeContas, TipoLancamento
from models.learning import DecisionMemory
from services.vision.extraction_service import (
    FechamentoCaixa,
    NotaFechamento,
    EntradaCartao,
)

logger = get_logger(__name__)


# ─── Modelos de Saída ─────────────────────────────────────────────────────────

@dataclass
class AccountingEntry:
    """Resultado tipado do mapeamento de uma linha do fechamento."""
    descricao_original: str
    valor: float
    codigo_conta: str
    descricao_conta: str
    tipo_lancamento: str
    caixa_destino: str
    confianca: float
    metodo_match: str
    company_id: str = ""
    requer_confirmacao: bool = False
    requer_justificativa: bool = False
    avisos: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "descricao_original":  self.descricao_original,
            "valor":               self.valor,
            "codigo_conta":        self.codigo_conta,
            "descricao_conta":     self.descricao_conta,
            "tipo_lancamento":     self.tipo_lancamento,
            "caixa_destino":       self.caixa_destino,
            "confianca":           round(self.confianca, 2),
            "metodo_match":        self.metodo_match,
            "company_id":          self.company_id,
            "requer_confirmacao":  self.requer_confirmacao,
            "requer_justificativa":self.requer_justificativa,
            "avisos":              self.avisos,
        }


@dataclass
class FechamentoContabilizado:
    session_id: str
    company_id: str
    responsavel: Optional[str]
    data: Optional[date]
    total_vendas: Optional[float]
    entradas: list[AccountingEntry] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def total_mapeado(self) -> float:
        return round(sum(e.valor for e in self.entradas), 2)


# ─── Matriz de Cartões ────────────────────────────────────────────────────────

# Prioridade 1 — PREMMIA (independente de bandeira)
_RE_PREMMIA = re.compile(r"\bpremmi[ao]?\b", re.I)

# Prioridade 2 — PIX / PAGPIX
_RE_PIX = re.compile(
    r"\bpix\b|\bpagpix\b|\bpospix\b|\bpos\s*pix\b|\bpag\s*vendas\b|\bmantra\b",
    re.I,
)

# Prioridade 3 — Cartões convencionais (PAGBANK)
_RE_CARTAO_CONV = re.compile(
    r"\bvisa\b|\bmaster(card)?\b|\belo\b|\bmaestro\b|\bamex\b|\bhiper(card)?\b",
    re.I,
)

# ─── Service ──────────────────────────────────────────────────────────────────

class AccountingService:
    """
    Classificação semântica multi-tenant.
    Cada chamada recebe um company_id para permitir regras específicas por empresa.
    """

    def __init__(self) -> None:
        PlanoDeContas.build_name_map()
        self._memorias: list[DecisionMemory] = []
        # Cache de planos customizados: company_id → {texto: AccountCode}
        self._custom_plans: dict[str, dict[str, AccountCode]] = {}
        logger.info("AccountingService (multi-tenant) inicializado.")

    # ── API Pública ───────────────────────────────────────────────────────────

    def classify_entry(
        self,
        text_input: str,
        valor: float,
        company_id: str,
        frentista_id: Optional[int] = None,
    ) -> AccountingEntry:
        """
        Classifica uma entrada de texto em um AccountingEntry.
        Assinatura compatível com o prompt de requisito.

        Args:
            text_input:  Texto bruto da linha (ex: 'Wanderson 20,00', 'PREMMIA VISA 50,00')
            valor:       Valor numérico já extraído
            company_id:  ID da empresa (multi-tenant)
            frentista_id: telegram_id do frentista (opcional — para memória personalizada)
        """
        texto_norm = _norm(text_input)

        # Camada 1: Matriz de cartões
        conta, conf, metodo = self._match_cartao(texto_norm)

        # Camada 2: Plano customizado da empresa
        if conta is None:
            conta, conf, metodo = self._match_custom(texto_norm, company_id)

        # Camada 3: DecisionMemory (aprendizado validado pelo Master)
        if conta is None:
            conta, conf, metodo = self._match_memoria(texto_norm, frentista_id)

        # Camada 4: Fuzzy
        if conta is None:
            conta, conf, metodo = self._match_fuzzy(texto_norm)

        # Fallback
        if conta is None:
            return AccountingEntry(
                descricao_original=text_input, valor=valor,
                codigo_conta="NAO_CLASSIFICADO",
                descricao_conta="Não classificado — revisar manualmente",
                tipo_lancamento=TipoLancamento.DESPESA.value,
                caixa_destino="CAIXA(POSTO)",
                confianca=0.0, metodo_match="nao_classificado",
                company_id=company_id,
                requer_confirmacao=True,
                avisos=[f"Sem match: '{text_input}'"],
            )

        entry = AccountingEntry(
            descricao_original=text_input,
            valor=valor,
            codigo_conta=conta.codigo,
            descricao_conta=conta.descricao,
            tipo_lancamento=conta.tipo.value,
            caixa_destino=conta.caixa_destino.value,
            confianca=conf,
            metodo_match=metodo,
            company_id=company_id,
            requer_confirmacao=conf < 0.75,
            requer_justificativa=conta.requer_justificativa,
        )

        logger.debug(
            "[Accounting] company=%s '%s' → %s (conf=%.2f, %s)",
            company_id, text_input, conta.codigo, conf, metodo,
        )
        return entry

    def contabilizar_fechamento(
        self,
        fc: FechamentoCaixa,
        session_id: str,
        company_id: str,
        frentista_id: Optional[int] = None,
    ) -> FechamentoContabilizado:
        """Contabiliza todas as entradas de um FechamentoCaixa."""
        resultado = FechamentoContabilizado(
            session_id=session_id,
            company_id=company_id,
            responsavel=fc.responsavel,
            data=fc.data,
            total_vendas=fc.total_vendas,
            avisos=list(fc.avisos_extracao),
        )

        for nota in fc.notas:
            e = self.classify_entry(nota.descricao, nota.valor, company_id, frentista_id)
            resultado.entradas.append(e)

        for cartao in fc.cartoes:
            e = self._classificar_cartao_entrada(cartao, company_id)
            resultado.entradas.append(e)

        if fc.especie_dinheiro > 0:
            resultado.entradas.append(self._entry_especie(
                "Espécie – Dinheiro", fc.especie_dinheiro, company_id, "moeda=false"
            ))
        if fc.especie_moedas > 0:
            resultado.entradas.append(self._entry_especie(
                "Espécie – Moedas", fc.especie_moedas, company_id, "moeda=true"
            ))
        if fc.vales > 0:
            resultado.entradas.append(AccountingEntry(
                descricao_original="Vales", valor=fc.vales,
                codigo_conta=PlanoDeContas.VALE.codigo,
                descricao_conta=PlanoDeContas.VALE.descricao,
                tipo_lancamento=PlanoDeContas.VALE.tipo.value,
                caixa_destino=PlanoDeContas.VALE.caixa_destino.value,
                confianca=1.0, metodo_match="regra_vale", company_id=company_id,
            ))
        return resultado

    def carregar_memorias(self, memorias: list[DecisionMemory]) -> None:
        self._memorias = memorias

    def registrar_plano_custom(
        self, company_id: str, mapa: dict[str, str]
    ) -> None:
        """
        Registra um plano de contas customizado para uma empresa.
        mapa: {palavra_chave: codigo_conta}
        """
        self._custom_plans[company_id] = {
            k.lower(): PlanoDeContas.por_codigo(v) or _conta_ad_hoc(v)
            for k, v in mapa.items()
        }

    # ── Camadas de Match ──────────────────────────────────────────────────────

    @staticmethod
    def _match_cartao(
        texto: str,
    ) -> tuple[Optional[AccountCode], float, str]:
        """
        Matriz de cartões — PRIORIDADE MÁXIMA.
        1. PREMMIA → fidelidade (código 1.05)
        2. PIX/PAGPIX → código 1.04
        3. Bandeiras convencionais → PAGBANK código 1.01.03
        """
        if _RE_PREMMIA.search(texto):
            return PlanoDeContas.PREMMIA_FIDELIDADE, 0.97, "matriz_premmia"

        if _RE_PIX.search(texto):
            return PlanoDeContas.PAGBANK_PIX, 0.97, "matriz_pix"

        if _RE_CARTAO_CONV.search(texto):
            conta = (
                PlanoDeContas.PAGBANK_DEBITO
                if re.search(r"\bdeb\w*\b|\bmaestro\b", texto, re.I)
                else PlanoDeContas.PAGBANK_CREDITO
            )
            return conta, 0.95, "matriz_pagbank"

        return None, 0.0, ""

    def _match_custom(
        self, texto: str, company_id: str
    ) -> tuple[Optional[AccountCode], float, str]:
        mapa = self._custom_plans.get(company_id, {})
        for chave, conta in mapa.items():
            if chave in texto and conta:
                return conta, 0.93, "custom_empresa"
        return None, 0.0, ""

    def _match_memoria(
        self, texto: str, frentista_id: Optional[int]
    ) -> tuple[Optional[AccountCode], float, str]:
        candidatos = [
            m for m in self._memorias
            if (m.frentista_telegram_id == frentista_id or m.frentista_telegram_id is None)
            and _sim(m.texto_detectado, texto) >= 0.85
        ]
        if not candidatos:
            return None, 0.0, ""
        melhor = max(candidatos, key=lambda m: m.confianca_match)
        conta = PlanoDeContas.por_codigo(melhor.codigo_correto)
        melhor.aplicar()
        return conta, melhor.confianca_match, "memoria_decisao"

    @staticmethod
    def _match_exato(texto: str) -> tuple[Optional[AccountCode], float, str]:
        for chave, conta in PlanoDeContas.NOME_PARA_CODIGO.items():
            if chave in texto:
                return conta, 0.93, "exato"
        return None, 0.0, ""

    @staticmethod
    def _match_fuzzy(texto: str) -> tuple[Optional[AccountCode], float, str]:
        melhor_score, melhor_conta = 0.0, None
        for chave, conta in PlanoDeContas.NOME_PARA_CODIGO.items():
            s = _sim(texto, chave)
            if s > melhor_score:
                melhor_score, melhor_conta = s, conta
        if melhor_score >= 0.70 and melhor_conta:
            return melhor_conta, melhor_score * 0.9, "fuzzy"
        return None, 0.0, ""

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _classificar_cartao_entrada(
        self, cartao: EntradaCartao, company_id: str
    ) -> AccountingEntry:
        """Mapeia EntradaCartao usando a matriz de cartões."""
        texto = cartao.descricao
        conta, conf, metodo = self._match_cartao(_norm(texto))
        if conta is None:
            # Fallback por modalidade
            if cartao.modalidade == "PIX" or cartao.is_pix_manual:
                conta, conf = PlanoDeContas.PAGBANK_PIX, 0.90
            elif cartao.modalidade == "DEBITO":
                conta, conf = PlanoDeContas.PAGBANK_DEBITO, 0.90
            else:
                conta, conf = PlanoDeContas.PAGBANK_CREDITO, 0.85
            metodo = "regra_cartao_fallback"

        return AccountingEntry(
            descricao_original=texto, valor=cartao.valor,
            codigo_conta=conta.codigo, descricao_conta=conta.descricao,
            tipo_lancamento=conta.tipo.value, caixa_destino=conta.caixa_destino.value,
            confianca=conf, metodo_match=metodo, company_id=company_id,
        )

    @staticmethod
    def _entry_especie(
        descricao: str, valor: float, company_id: str, obs: str = ""
    ) -> AccountingEntry:
        """Espécie e moedas → sempre CAIXA(POSTO)."""
        return AccountingEntry(
            descricao_original=descricao, valor=valor,
            codigo_conta=PlanoDeContas.DINHEIRO_CAIXA.codigo,
            descricao_conta=PlanoDeContas.DINHEIRO_CAIXA.descricao,
            tipo_lancamento=PlanoDeContas.DINHEIRO_CAIXA.tipo.value,
            caixa_destino="CAIXA(POSTO)",   # Moedas: regra explícita
            confianca=1.0, metodo_match="regra_especie",
            company_id=company_id,
        )


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _norm(t: str) -> str:
    t = t.lower().strip()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _conta_ad_hoc(codigo: str) -> AccountCode:
    """Cria um AccountCode genérico para códigos customizados não mapeados."""
    from models.accounts import TipoLancamento, CaixaDestino
    return AccountCode(
        codigo=codigo,
        descricao=f"Conta customizada {codigo}",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
    )
