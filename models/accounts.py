# models/accounts.py
"""
Plano de Contas do Grupo Lisboa / Posto Real.
Toda classificação contábil passa por aqui.
v2 — adicionados: DIARIA_HORA_EXTRA, MANUTENCAO_BICO_BOMBA, PIX_AVULSO
"""
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ─── Enumerações de Tipo ──────────────────────────────────────────────────────

class TipoLancamento(str, Enum):
    RECEITA = "RECEITA"
    DESPESA = "DESPESA"
    TRANSFERENCIA = "TRANSFERENCIA"
    PENDENTE_CONCILIACAO = "PENDENTE_CONCILIACAO"


class CaixaDestino(str, Enum):
    CAIXA_POSTO = "CAIXA(POSTO)"
    BANCO = "BANCO"
    PENDENTE = "PENDENTE"


class BandeiraCartao(str, Enum):
    VISA = "VISA"
    MASTERCARD = "MASTERCARD"
    ELO = "ELO"
    AMEX = "AMEX"
    HIPERCARD = "HIPERCARD"
    PIX = "PIX"
    DESCONHECIDA = "DESCONHECIDA"


class ModalidadeCartao(str, Enum):
    DEBITO = "DEBITO"
    CREDITO_1X = "CREDITO_1X"
    CREDITO_PARCELADO = "CREDITO_PARCELADO"
    PIX = "PIX"


# ─── Plano de Contas ──────────────────────────────────────────────────────────

class AccountCode(BaseModel):
    """Representa um código contábil do Plano de Contas."""
    codigo: str = Field(..., description="Ex: 2.03.02.023")
    descricao: str
    tipo: TipoLancamento
    caixa_destino: CaixaDestino = CaixaDestino.CAIXA_POSTO
    requer_justificativa: bool = Field(
        default=False,
        description="Se True, o bot pede justificativa ao lançar.",
    )
    observacao: Optional[str] = None

    class Config:
        frozen = True  # imutável após criação


class PlanoDeContas:
    """
    Singleton com todos os códigos contábeis mapeados.
    Fonte única de verdade — altere aqui, reflete em todo o sistema.
    """

    # ── Pessoal / RH ─────────────────────────────────────────────────────────
    FOLGUISTAS = AccountCode(
        codigo="2.03.02.023",
        descricao="Folguistas (Frentistas de Folga)",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
    )

    DIARIA_HORA_EXTRA = AccountCode(
        codigo="2.03.02.008",
        descricao="Diária / Hora Extra (Jeymerson, Leandro, etc.)",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
        observacao="Pagamentos de diária ou hora extra a funcionários do posto.",
    )

    # ── Terceiros / Serviços ─────────────────────────────────────────────────
    TERCEIROS_SERVICOS = AccountCode(
        codigo="2.03.01.020",
        descricao="Terceiros – Serviços (Pedreiro, Eletricista, etc.)",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
    )

    WANDERSON_REEMBOLSO_MOTO = AccountCode(
        codigo="2.03.01.016",
        descricao="Wanderson – Reembolso Deslocamento Moto / Abastecimento",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
        observacao="Deslocamento/abastecimento da moto do Wanderson a serviço do posto.",
    )

    MANUTENCAO_BICO_BOMBA = AccountCode(
        codigo="2.03.01.002.002",
        descricao="Manutenção de Bico / Bomba (Lacre SA e similares)",
        tipo=TipoLancamento.DESPESA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
        observacao="Lacre, reparo ou troca de bico/bomba de combustível.",
    )

    # ── Presidência / Diretoria ──────────────────────────────────────────────
    MOISES_PRESIDENCIA = AccountCode(
        codigo="2.02.02",
        descricao="Moisés – Presidência (Pendente de Conciliação)",
        tipo=TipoLancamento.PENDENTE_CONCILIACAO,
        caixa_destino=CaixaDestino.PENDENTE,
        requer_justificativa=True,
    )

    # ── Cartões / Maquininhas ────────────────────────────────────────────────
    # ── Cartões / Maquininhas — Códigos ERP Definitivos ────────────────────
    PAGBANK_DEBITO = AccountCode(
        codigo="1.01.03",
        descricao="PagBank – Débito / Crédito (cartões convencionais)",
        tipo=TipoLancamento.RECEITA,
        caixa_destino=CaixaDestino.BANCO,
        observacao="Visa, Mastercard, Elo, Maestro, Amex via PagBank.",
    )

    PAGBANK_CREDITO = AccountCode(
        codigo="1.01.03",
        descricao="PagBank – Crédito",
        tipo=TipoLancamento.RECEITA,
        caixa_destino=CaixaDestino.BANCO,
    )

    PAGBANK_PIX = AccountCode(
        codigo="1.04",
        descricao="PagPix – PIX (PagBank PIX)",
        tipo=TipoLancamento.RECEITA,
        caixa_destino=CaixaDestino.BANCO,
        observacao="PosPix, PAG VENDAS, MANTRA e qualquer PIX via PagBank.",
    )

    PREMMIA_FIDELIDADE = AccountCode(
        codigo="1.05",
        descricao="Premmia – Fidelidade (independente de bandeira)",
        tipo=TipoLancamento.RECEITA,
        caixa_destino=CaixaDestino.BANCO,
        observacao="Programa de fidelidade Premmia. Código a confirmar com contabilidade.",
    )

    # ── Espécie ──────────────────────────────────────────────────────────────
    DINHEIRO_CAIXA = AccountCode(
        codigo="1.01.01.001",
        descricao="Espécie – Caixa do Posto",
        tipo=TipoLancamento.RECEITA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
        observacao="Inclui moedas e notas sem comprovante de sangria.",
    )

    SANGRIA = AccountCode(
        codigo="1.01.01.002",
        descricao="Sangria – Retirada de Caixa",
        tipo=TipoLancamento.TRANSFERENCIA,
        caixa_destino=CaixaDestino.BANCO,
        requer_justificativa=True,
    )

    VALE = AccountCode(
        codigo="1.01.01.003",
        descricao="Vale (desconto em folha ou acerto posterior)",
        tipo=TipoLancamento.TRANSFERENCIA,
        caixa_destino=CaixaDestino.CAIXA_POSTO,
    )

    # ─────────────────────────────────────────────────────────────────────────
    # Mapa nome → AccountCode  (populado por build_name_map no startup)
    # ─────────────────────────────────────────────────────────────────────────
    NOME_PARA_CODIGO: dict[str, "AccountCode"] = {}

    @classmethod
    def build_name_map(cls) -> None:
        """
        Constrói o mapa de palavras-chave → AccountCode.
        Ordem importa: chaves mais específicas primeiro.
        Executar UMA vez no startup.
        """
        cls.NOME_PARA_CODIGO = {
            # ── Wanderson (regra: qualquer contexto → reembolso moto) ──
            "wanderson": cls.WANDERSON_REEMBOLSO_MOTO,
            "abastecimento": cls.WANDERSON_REEMBOLSO_MOTO,

            # ── Moisés / Presidência ──
            "moises": cls.MOISES_PRESIDENCIA,
            "moisés": cls.MOISES_PRESIDENCIA,
            "presidencia": cls.MOISES_PRESIDENCIA,
            "presidência": cls.MOISES_PRESIDENCIA,

            # ── RH / Folga ──
            "folguista": cls.FOLGUISTAS,
            "folga": cls.FOLGUISTAS,

            # ── Diária / Hora Extra ──
            "jeymerson": cls.DIARIA_HORA_EXTRA,
            "leandro": cls.DIARIA_HORA_EXTRA,
            "diaria": cls.DIARIA_HORA_EXTRA,
            "diária": cls.DIARIA_HORA_EXTRA,
            "hora extra": cls.DIARIA_HORA_EXTRA,

            # ── Manutenção Bico/Bomba ──
            "lacre sa": cls.MANUTENCAO_BICO_BOMBA,
            "lacre": cls.MANUTENCAO_BICO_BOMBA,
            "bico": cls.MANUTENCAO_BICO_BOMBA,
            "bomba": cls.MANUTENCAO_BICO_BOMBA,

            # ── Terceiros genéricos ──
            "pedreiro": cls.TERCEIROS_SERVICOS,
            "eletricista": cls.TERCEIROS_SERVICOS,
            "terceiro": cls.TERCEIROS_SERVICOS,

            # ── Premmia (máxima prioridade na matriz de cartões) ──
            "premmia": cls.PREMMIA_FIDELIDADE,
            "premia": cls.PREMMIA_FIDELIDADE,

            # ── PIX / PagPix ──
            "pagpix": cls.PAGBANK_PIX,
            "pospix": cls.PAGBANK_PIX,
            "pos pix": cls.PAGBANK_PIX,
            "pag vendas": cls.PAGBANK_PIX,
            "pagvendas": cls.PAGBANK_PIX,
            "mantra": cls.PAGBANK_PIX,
            "pix": cls.PAGBANK_PIX,

            # ── PagBank (cartões convencionais — 1.01.03) ──
            "pagbank": cls.PAGBANK_CREDITO,
            "visa": cls.PAGBANK_DEBITO,
            "master": cls.PAGBANK_DEBITO,
            "mastercard": cls.PAGBANK_DEBITO,
            "elo": cls.PAGBANK_DEBITO,
            "maestro": cls.PAGBANK_DEBITO,

            # ── Espécie ──
            "vale": cls.VALE,
            "sangria": cls.SANGRIA,
        }

    @classmethod
    def get_all(cls) -> list["AccountCode"]:
        return [
            cls.FOLGUISTAS,
            cls.DIARIA_HORA_EXTRA,
            cls.TERCEIROS_SERVICOS,
            cls.WANDERSON_REEMBOLSO_MOTO,
            cls.MANUTENCAO_BICO_BOMBA,
            cls.MOISES_PRESIDENCIA,
            cls.PAGBANK_DEBITO,
            cls.PAGBANK_CREDITO,
            cls.PAGBANK_PIX,
            cls.PREMMIA_FIDELIDADE,
            cls.DINHEIRO_CAIXA,
            cls.SANGRIA,
            cls.VALE,
        ]

    @classmethod
    def por_codigo(cls, codigo: str) -> Optional["AccountCode"]:
        """Busca um AccountCode pelo código contábil exato."""
        return next((a for a in cls.get_all() if a.codigo == codigo), None)
