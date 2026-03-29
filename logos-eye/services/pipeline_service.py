# services/pipeline_service.py
"""
PipelineService — Orquestrador central do Logos Eye Alfa.

Fluxo por imagem:
  1. OCRService.run(img)           → list[OCRResult]
  2. ExtractionService.extrair()   → FechamentoCaixa
  3. EmployeeService.extrair_de_texto() → funcionários identificados
  4. AccountingService.contabilizar_fechamento() → FechamentoContabilizado
  5. GoldHint patch (se houver dica de ouro registrada)
  6. ContingencyService: detectar blur, sugestão preditiva
  7. Build AmbiguityQuestion p/ campos de baixa confiança
  8. Converter para POSCardTransaction / CashTransaction (ClosingSession)

Modo Calibração:
  Quando MODO_CALIBRACAO=True, TODAS as dúvidas vão ao Master
  (tratado no handlers.py via master_mode_service). O pipeline apenas
  produz os dados — não decide para onde vai a pergunta.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

from core.logging import get_logger
from models.transactions import (
    AmbiguityQuestion,
    CashTransaction,
    POSCardTransaction,
    QuestionType,
    TransactionStatus,
)
from services.accounting_service import AccountingService, FechamentoContabilizado
from services.employee_service import EmployeeService, ResultadoIdentificacao
from services.gateway_selector import GatewaySelector
from services.vision.extraction_service import (
    EntradaCartao,
    ExtractionService,
    FechamentoCaixa,
    NotaFechamento,
)
from services.vision.ocr_service import OCRResult, OCRService
from services.voice.gold_hint import ExtractionPatch, gold_hint_processor

logger = get_logger(__name__)

# Confiança mínima para não gerar pergunta
_CONF_OK = 0.72
# Confiança abaixo disso → solicita close-up
_CONF_CLOSEUP = 0.35


# ─── Resultado rico do pipeline ───────────────────────────────────────────────

@dataclass
class PipelineResultado:
    """Resultado completo de uma imagem processada pelo pipeline."""
    session_id: str
    company_id: str

    # Texto bruto do OCR
    texto_ocr: str = ""
    confianca_media_ocr: float = 0.0

    # Estrutura extraída + contabilização
    fechamento_caixa: Optional[FechamentoCaixa] = None
    fechamento_contabil: Optional[FechamentoContabilizado] = None

    # Funcionários identificados no texto
    funcionarios: list[ResultadoIdentificacao] = field(default_factory=list)

    # Transações convertidas para o formato ClosingSession
    cartoes_pos: list[POSCardTransaction] = field(default_factory=list)
    notas_caixa: list[CashTransaction] = field(default_factory=list)

    # Perguntas de ambiguidade geradas
    perguntas: list[AmbiguityQuestion] = field(default_factory=list)

    # Avisos do pipeline
    avisos: list[str] = field(default_factory=list)

    # Solicitações de close-up (campos borrados)
    campos_closeup: list[str] = field(default_factory=list)

    @property
    def tem_divergencia(self) -> bool:
        if not self.fechamento_caixa:
            return False
        fc = self.fechamento_caixa
        if fc.total_vendas and fc.total_prestado:
            return abs(fc.total_vendas - fc.total_prestado) > 10.0
        return False

    @property
    def divergencia_brl(self) -> float:
        if not self.fechamento_caixa:
            return 0.0
        fc = self.fechamento_caixa
        if fc.total_vendas and fc.total_prestado:
            return round(abs(fc.total_vendas - fc.total_prestado), 2)
        return 0.0

    def resumo_markdown(self) -> str:
        """Resumo formatado para envio no Telegram."""
        linhas = [
            f"📋 *Fechamento — {self.fechamento_caixa.data or date.today():%d/%m/%Y}*",
        ]
        fc = self.fechamento_caixa
        if fc and fc.responsavel:
            linhas.append(f"👤 Operador: *{fc.responsavel}*")

        # Funcionários identificados via EmployeeService
        if self.funcionarios:
            nomes = ", ".join(
                f"{r.funcionario.primeiro_nome.capitalize()} [Ref {r.ref}]"
                for r in self.funcionarios if r.identificado
            )
            if nomes:
                linhas.append(f"🪪 Identificado(s): {nomes}")

        if fc and fc.total_vendas:
            linhas.append(f"💰 Total Vendas: *R$ {fc.total_vendas:,.2f}*")
        if fc and fc.total_prestado:
            linhas.append(f"🧾 Total Prestado: *R$ {fc.total_prestado:,.2f}*")
        if self.tem_divergencia:
            linhas.append(f"⚠️ *Divergência: R$ {self.divergencia_brl:,.2f}*")

        linhas.append("")
        linhas.append(f"💳 Cartões detectados: *{len(self.cartoes_pos)}*")

        for i, t in enumerate(self.cartoes_pos, 1):
            conf_min = min(t.confianca.values(), default=0.0)
            icone = "✅" if conf_min >= _CONF_OK else "⚠️" if conf_min > _CONF_CLOSEUP else "🔴"
            bandeira = t.bandeira or "?"
            valor = f"R$ {t.valor_brl:.2f}" if t.valor_brl else "R$ ?"
            conta = t.codigo_conta or "—"
            linhas.append(
                f"{icone} *{i}.* {bandeira} | {valor} | conta `{conta}`"
            )

        if self.notas_caixa:
            linhas.append(f"\n📝 Notas/Despesas: *{len(self.notas_caixa)}*")
            for n in self.notas_caixa:
                linhas.append(f"  • R$ {n.valor_brl:.2f} — `{n.codigo_conta or '?'}`")

        if self.avisos:
            linhas.append("\n⚠️ *Avisos:*")
            for a in self.avisos[:3]:
                linhas.append(f"  • {a}")

        return "\n".join(linhas)


# ─── Pipeline Service ─────────────────────────────────────────────────────────

class PipelineService:
    """
    Orquestrador principal: imagem → resultado contabilizado.

    Instanciado uma vez no bot.py e injetado nos handlers via init_services().
    """

    def __init__(
        self,
        ocr_service: OCRService,
        extraction_service: ExtractionService,
        accounting_service: AccountingService,
        employee_service: EmployeeService,
    ) -> None:
        self._ocr = ocr_service
        self._extraction = extraction_service
        self._accounting = accounting_service
        self._employee = employee_service
        logger.info("PipelineService inicializado.")

    # ── API Principal ─────────────────────────────────────────────────────────

    def processar_imagem(
        self,
        img_bytes: bytes,
        session_id: str,
        company_id: str = "posto_real",
        frentista_id: Optional[int] = None,
        frentista_nome: Optional[str] = None,
        gold_patch: Optional[ExtractionPatch] = None,
    ) -> PipelineResultado:
        """
        Processa uma imagem completa.

        Args:
            img_bytes:      Bytes da imagem (JPEG/PNG)
            session_id:     ID da ClosingSession
            company_id:     Tenant ID
            frentista_id:   telegram_id (para memória personalizada)
            frentista_nome: Nome do operador (fallback de OCR)
            gold_patch:     Patch de Dica de Ouro (voz → OCR boost)

        Returns:
            PipelineResultado com tudo que handlers.py precisa
        """
        resultado = PipelineResultado(session_id=session_id, company_id=company_id)

        # ── 1. OCR ────────────────────────────────────────────────────────────
        try:
            ocr_blocks: list[OCRResult] = self._ocr.run(img_bytes)
        except Exception as e:
            logger.error("[Pipeline] OCR falhou: %s", e)
            resultado.avisos.append(f"OCR falhou: {e}")
            return resultado

        if not ocr_blocks:
            resultado.avisos.append("OCR não retornou texto. Verifique a qualidade da foto.")
            return resultado

        # Monta texto completo e confiança média
        resultado.texto_ocr = "\n".join(b.texto for b in ocr_blocks)
        resultado.confianca_media_ocr = (
            sum(b.confianca for b in ocr_blocks) / len(ocr_blocks)
        )
        logger.info(
            "[Pipeline] OCR: %d blocos, conf_media=%.0f%%, session=%s",
            len(ocr_blocks), resultado.confianca_media_ocr * 100, session_id,
        )

        # Detecta campos borrados (close-up)
        try:
            from services.contingency_service import contingency_service
            campos_conf = {b.texto[:20]: b.confianca for b in ocr_blocks}
            resultado.campos_closeup = contingency_service.detectar_campo_borrado(campos_conf)
        except Exception:
            pass

        # ── 2. Extração estruturada ───────────────────────────────────────────
        try:
            texto = resultado.texto_ocr

            # Aplica GoldHint (boost de confiança em campos com contexto de voz)
            if gold_patch:
                campos_dict = {b.texto: (b.texto, b.confianca) for b in ocr_blocks}
                campos_patch = gold_patch.aplicar(campos_dict)
                texto_boost = " ".join(k for k in campos_patch)
                if texto_boost:
                    texto = texto_boost + "\n" + texto

            fc: FechamentoCaixa = self._extraction.extrair(texto)

            # Preenche responsável do frentista_nome se OCR não encontrou
            if not fc.responsavel and frentista_nome:
                fc.responsavel = frentista_nome

            resultado.fechamento_caixa = fc
            resultado.avisos.extend(fc.avisos_extracao)

        except Exception as e:
            logger.error("[Pipeline] Extraction falhou: %s", e)
            resultado.avisos.append(f"Extração falhou: {e}")
            return resultado

        # ── 3. Identificação de funcionários ─────────────────────────────────
        try:
            resultado.funcionarios = self._employee.extrair_de_texto(resultado.texto_ocr)
            identificados = [r for r in resultado.funcionarios if r.identificado]
            if identificados:
                logger.info(
                    "[Pipeline] Funcionários identificados: %s",
                    [r.funcionario.primeiro_nome for r in identificados],
                )
            # Preenche responsável via EmployeeService se ainda ausente
            if not fc.responsavel and identificados:
                fc.responsavel = identificados[0].funcionario.nome_completo

        except Exception as e:
            logger.warning("[Pipeline] EmployeeService falhou: %s", e)

        # ── 4. Contabilização ─────────────────────────────────────────────────
        try:
            fc_contabil = self._accounting.contabilizar_fechamento(
                fc, session_id, company_id, frentista_id
            )
            resultado.fechamento_contabil = fc_contabil
        except Exception as e:
            logger.error("[Pipeline] AccountingService falhou: %s", e)
            resultado.avisos.append(f"Contabilização falhou: {e}")
            # Continua sem contabilização para não bloquear o frentista

        # ── 5. Conversão para modelos ClosingSession ──────────────────────────
        resultado.cartoes_pos = self._converter_cartoes(fc, session_id, resultado.fechamento_contabil)
        resultado.notas_caixa = self._converter_notas(fc, session_id, resultado.fechamento_contabil)

        # ── 6. Perguntas de Ambiguidade ───────────────────────────────────────
        resultado.perguntas = self._gerar_perguntas(resultado, session_id)

        # ── 7. Sugestão Preditiva (tenta preencher funcionário sem nome) ──────
        try:
            from services.contingency_service import contingency_service
            for t in resultado.cartoes_pos:
                if t.valor_brl and not fc.responsavel:
                    sug = contingency_service.sugerir_colaborador(
                        company_id, t.valor_brl
                    )
                    if sug and sug.confianca >= 0.70:
                        resultado.avisos.append(
                            f"💡 Sugestão preditiva: {sug.nome_colaborador} "
                            f"(conf {sug.confianca:.0%})"
                        )
                        break
        except Exception:
            pass

        logger.info(
            "[Pipeline] Concluído: %d cartões, %d notas, %d perguntas | session=%s",
            len(resultado.cartoes_pos),
            len(resultado.notas_caixa),
            len(resultado.perguntas),
            session_id,
        )
        return resultado

    # ── Conversores ──────────────────────────────────────────────────────────

    def _converter_cartoes(
        self,
        fc: FechamentoCaixa,
        session_id: str,
        contabil: Optional[FechamentoContabilizado],
    ) -> list[POSCardTransaction]:
        """
        Converte EntradaCartao → POSCardTransaction.
        Insere código contábil do AccountingService.
        """
        conta_por_descricao: dict[str, str] = {}
        if contabil:
            for entry in contabil.entradas:
                conta_por_descricao[entry.descricao_original] = entry.codigo_conta

        cartoes: list[POSCardTransaction] = []
        for ec in fc.cartoes:
            # Resolve Ref via GatewaySelector
            resolucao = GatewaySelector.por_texto(ec.descricao)
            codigo_conta = (
                conta_por_descricao.get(ec.descricao)
                or resolucao.codigo_conta
                or None
            )

            t = POSCardTransaction(
                session_id=session_id,
                bandeira=ec.bandeira or resolucao.familia.value,
                modalidade=ec.modalidade or ("PIX" if ec.is_pix_manual else None),
                valor_brl=ec.valor,
                codigo_conta=codigo_conta,
                confianca={"valor_brl": ec.confianca, "bandeira": ec.confianca},
                status=TransactionStatus.PENDENTE,
            )
            cartoes.append(t)
        return cartoes

    def _converter_notas(
        self,
        fc: FechamentoCaixa,
        session_id: str,
        contabil: Optional[FechamentoContabilizado],
    ) -> list[CashTransaction]:
        """Converte NotaFechamento → CashTransaction."""
        conta_por_descricao: dict[str, str] = {}
        if contabil:
            for entry in contabil.entradas:
                conta_por_descricao[entry.descricao_original] = entry.codigo_conta

        notas: list[CashTransaction] = []

        # Notas / despesas
        for nota in fc.notas:
            codigo_conta = conta_por_descricao.get(nota.descricao) or None
            ct = CashTransaction(
                session_id=session_id,
                tipo=nota.tipo or "DESPESA",
                valor_brl=nota.valor,
                codigo_conta=codigo_conta,
                confianca={"valor_brl": 0.85},
            )
            notas.append(ct)

        # Espécie dinheiro
        if fc.especie_dinheiro > 0:
            notas.append(CashTransaction(
                session_id=session_id,
                tipo="ESPECIE",
                valor_brl=fc.especie_dinheiro,
                codigo_conta="1.02",
                confianca={"valor_brl": 0.95},
            ))

        # Espécie moedas
        if fc.especie_moedas > 0:
            notas.append(CashTransaction(
                session_id=session_id,
                tipo="MOEDA",
                valor_brl=fc.especie_moedas,
                codigo_conta="1.02",
                confianca={"valor_brl": 0.90},
            ))

        return notas

    def _gerar_perguntas(
        self, resultado: PipelineResultado, session_id: str
    ) -> list[AmbiguityQuestion]:
        """
        Gera AmbiguityQuestion para:
          - Campos de baixa confiança nas EntradaCartao
          - Campos totalmente ausentes (bandeira?, valor?)
          - Operador não identificado
        """
        perguntas: list[AmbiguityQuestion] = []
        fc = resultado.fechamento_caixa

        for t in resultado.cartoes_pos:
            conf_bandeira = t.confianca.get("bandeira", 0.0)
            conf_valor = t.confianca.get("valor_brl", 0.0)

            # Bandeira incerta
            if conf_bandeira < _CONF_OK:
                perguntas.append(AmbiguityQuestion(
                    session_id=session_id,
                    transaction_id=t.id,
                    question_type=QuestionType.BANDEIRA,
                    campo_alvo="bandeira",
                    valor_ocr=t.bandeira,
                    opcoes=["PREMMIA", "PIX", "VISA", "ELO", "MASTERCARD", "AMEX"],
                    pergunta_texto=(
                        f"💳 Qual a bandeira?\n"
                        f"OCR leu: `{t.bandeira or 'não identificado'}`\n"
                        f"Valor: R$ {t.valor_brl:.2f}" if t.valor_brl else
                        f"💳 Qual a bandeira? (OCR leu: `{t.bandeira or '?'}`)"
                    ),
                ))

            # Valor incerto
            if conf_valor < _CONF_OK and t.valor_brl is None:
                perguntas.append(AmbiguityQuestion(
                    session_id=session_id,
                    transaction_id=t.id,
                    question_type=QuestionType.VALOR,
                    campo_alvo="valor_brl",
                    valor_ocr=None,
                    opcoes=[],
                    pergunta_texto=(
                        f"💰 Não consegui ler o valor desta transação.\n"
                        f"Bandeira: {t.bandeira or '?'}\nDigite o valor (ex: 150,00):"
                    ),
                ))

        # Responsável não identificado
        if fc and not fc.responsavel and not resultado.funcionarios:
            perguntas.append(AmbiguityQuestion(
                session_id=session_id,
                transaction_id="session",
                question_type=QuestionType.NOME_BENEFICIARIO,
                campo_alvo="responsavel",
                valor_ocr=None,
                opcoes=[],
                pergunta_texto=(
                    "👤 Não identifiquei o operador nesta foto.\n"
                    "Digite o nome ou Ref do frentista (ex: Wanderson ou 00023):"
                ),
            ))

        # Total vendas ausente
        if fc and fc.total_vendas is None and resultado.cartoes_pos:
            perguntas.append(AmbiguityQuestion(
                session_id=session_id,
                transaction_id="session",
                question_type=QuestionType.CONFIRMACAO_GERAL,
                campo_alvo="total_vendas",
                valor_ocr=None,
                opcoes=[],
                pergunta_texto=(
                    "📊 Não localizei o *Total de Vendas* na imagem.\n"
                    "Digite o valor total (ex: 4.500,00):"
                ),
            ))

        return perguntas
