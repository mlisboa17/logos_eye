# services/telegram/handlers.py
"""
Handlers do bot Telegram — toda a lógica de interação com o frentista.

Fluxo principal:
  /start → aguarda foto
  FOTO → processa → envia resumo com botões
  CALLBACK → confirmar / corrigir / responder perguntas
  TEXTO → resposta de digitação manual
"""
from __future__ import annotations
import io
import uuid
from datetime import datetime
from typing import Optional

from aiogram import Router, F
from aiogram.types import (
    Message,
    CallbackQuery,
    PhotoSize,
)
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from core.config import settings
from core.logging import get_logger
from models.transactions import ClosingSession, TransactionStatus, AmbiguityQuestion
from models.audit import AuditLog, AuditAction
from models.confirmation import ConfirmationLevel, FieldType
from services.vision import CardFieldDetector
from services.classifier import ClassifierService
from services.learning_service import LearningService
from services.confirmation_service import ConfirmationService
from services.erp.erp_service import ERPService
from services.pipeline_service import PipelineService
from services.master_mode import master_mode_service
from services.voice.voice_processor import VoiceProcessor, VoiceProcessorError
from services.voice.intent_parser import IntentParser, TipoIntencao
from services.voice.tts_service import TTSService, VozTemplate
from services.voice.gold_hint import gold_hint_processor
from services.contingency_service import contingency_service, AuditStatus
from services.gateway_selector import GatewaySelector
from .keyboards import (
    kb_confirmar_transacao,
    kb_bandeira,
    kb_modalidade,
    kb_exportar_sessao,
    kb_opcoes_livres,
    kb_sim_nao,
    kb_contingencia,
    kb_divergencia,
    kb_sugestao_preditiva,
    kb_closeup_recebido,
    kb_postit_resolvido,
    kb_master_confirmation,
    kb_field_correction,
    kb_correction_menu,
    kb_learning_stats,
)

logger = get_logger(__name__)
router = Router()

# Instâncias dos serviços (inicializadas no bot.py)
_detector: Optional[CardFieldDetector] = None
_classifier: Optional[ClassifierService] = None
_learning: Optional[LearningService] = None
_confirmation: Optional[ConfirmationService] = None
_erp: Optional[ERPService] = None
_pipeline: Optional[PipelineService] = None
_voice_processor: Optional[VoiceProcessor] = None
_intent_parser: IntentParser = IntentParser()
_tts: Optional[TTSService] = None


def init_services(
    detector: CardFieldDetector,
    classifier: ClassifierService,
    learning: LearningService,
    confirmation: ConfirmationService,
    erp: ERPService,
    pipeline: PipelineService,
    voice_processor: Optional[VoiceProcessor] = None,
    tts_service: Optional[TTSService] = None,
) -> None:
    global _detector, _classifier, _learning, _confirmation, _erp, _pipeline, _voice_processor, _tts
    _detector = detector
    _classifier = classifier
    _learning = learning
    _confirmation = confirmation
    _erp = erp
    _pipeline = pipeline
    _voice_processor = voice_processor or VoiceProcessor(modelo="base")
    _tts = tts_service or TTSService()


# Sessões ativas em memória (em produção → Redis via Supabase)
_sessoes: dict[int, ClosingSession] = {}

# company_id por user_id (multi-tenant)
_company_map: dict[int, str] = {}

def _get_company_id(telegram_id: int) -> str:
    """Resolve o company_id do usuário. Fallback = 'posto_real'."""
    return _company_map.get(telegram_id, "posto_real")
_perguntas_ativas: dict[str, AmbiguityQuestion] = {}
_aguardando_manual: dict[int, tuple[str, str]] = {}  # user_id → (question_id, campo)


# ─── FSM States ──────────────────────────────────────────────────────────────

class FechamentoStates(StatesGroup):
    aguardando_foto = State()
    aguardando_mais_fotos = State()
    respondendo_perguntas = State()
    aguardando_justificativa = State()
    aguardando_input_manual = State()


# ─── Guard de Autorização ─────────────────────────────────────────────────────

def _autorizado(user_id: int) -> bool:
    if not settings.TELEGRAM_ALLOWED_CHAT_IDS:
        return True  # sem whitelist = aberto (dev)
    return user_id in settings.TELEGRAM_ALLOWED_CHAT_IDS


# ─── /start ──────────────────────────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    if not _autorizado(message.from_user.id):
        await message.answer("⛔ Acesso não autorizado.")
        return

    await state.set_state(FechamentoStates.aguardando_foto)

    # Banner adicional para o Master em modo calibração
    extra = ""
    if master_mode_service.ativo and message.from_user.id == master_mode_service.master_id:
        status = master_mode_service.get_status()
        extra = f"\n\n{status}"

    await message.answer(
        "👁 *Logos Eye — Alfa*\n\n"
        "Envie a foto do fechamento de caixa.\n"
        "Pode enviar múltiplas fotos — quando terminar, envie /processar"
        + extra,
        parse_mode="Markdown",
    )


@router.message(Command("status_calibracao"))
async def cmd_status_calibracao(message: Message) -> None:
    """Exibe o progresso do Modo Treinador Master (apenas para o Master)."""
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return
    status = master_mode_service.get_status()
    pendentes = master_mode_service.listar_pendentes()
    texto = str(status)
    if pendentes:
        texto += f"\n\n⏳ *{len(pendentes)} pergunta(s) aguardando resposta.*"
    await message.answer(texto, parse_mode="Markdown")


@router.message(Command("ok_calibracao"))
async def cmd_ok_calibracao(message: Message) -> None:
    """
    Master confirma uma leitura do sistema durante calibração.
    Uso: /ok_calibracao <id>
    """
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=1)
    if len(partes) < 2:
        await message.answer("Uso: /ok_calibracao <id_da_pergunta>")
        return

    pergunta_id = partes[1].strip()
    pergunta = master_mode_service.registrar_resposta(
        pergunta_id, {"acao": "confirmado"}
    )

    if not pergunta:
        await message.answer(f"❌ ID `{pergunta_id}` não encontrado.", parse_mode="Markdown")
        return

    status = master_mode_service.get_status()
    await message.answer(
        f"✅ Calibração #{pergunta_id} confirmada.\n{status}",
        parse_mode="Markdown",
    )

    # Notifica o frentista se diferente do Master
    if pergunta.frentista_telegram_id != master_mode_service.master_id:
        try:
            await message.bot.send_message(
                pergunta.frentista_telegram_id,
                master_mode_service.mensagem_confirmado_frentista(pergunta.session_id),
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.warning("[MasterMode] Falha ao notificar frentista: %s", e)


@router.message(Command("corrigir_calibracao"))
async def cmd_corrigir_calibracao(message: Message) -> None:
    """
    Master corrige um campo durante calibração.
    Uso: /corrigir_calibracao <id> <campo>=<valor_correto>
    Ex:  /corrigir_calibracao a3b2c1d4 bandeira=PREMMIA
    """
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=2)
    if len(partes) < 3 or "=" not in partes[2]:
        await message.answer(
            "Uso: /corrigir_calibracao <id> <campo>=<valor>\n"
            "Ex:   /corrigir_calibracao a3b2 bandeira=PREMMIA"
        )
        return

    pergunta_id = partes[1].strip()
    campo_valor = partes[2].strip()
    campo, _, valor = campo_valor.partition("=")

    pergunta = master_mode_service.registrar_resposta(
        pergunta_id, {"acao": "corrigido", "campo": campo.strip(), "valor": valor.strip()}
    )

    if not pergunta:
        await message.answer(f"❌ ID `{pergunta_id}` não encontrado.", parse_mode="Markdown")
        return

    # Aciona aprendizado se learning service disponível
    if _learning and pergunta.tipo == "ambiguidade":
        campos = pergunta.payload.get("campos_ambiguos", [])
        for c in campos:
            if c.get("campo") == campo.strip():
                try:
                    await _learning.salvar_decisao(
                        texto_detectado=c.get("valor_ocr", ""),
                        codigo_sugerido=c.get("codigo_sugerido", ""),
                        codigo_correto=valor.strip(),
                        campo=campo.strip(),
                        frentista_id=pergunta.frentista_telegram_id,
                    )
                except Exception as e:
                    logger.warning("[MasterMode] Erro ao salvar decisão: %s", e)

    status = master_mode_service.get_status()
    await message.answer(
        f"✅ Calibração #{pergunta_id} corrigida: {campo}={valor}\n{status}",
        parse_mode="Markdown",
    )


@router.message(Command("justificar_calibracao"))
async def cmd_justificar_calibracao(message: Message) -> None:
    """
    Master justifica um alerta crítico durante calibração.
    Uso: /justificar_calibracao <id> <justificativa livre>
    """
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=2)
    if len(partes) < 3:
        await message.answer(
            "Uso: /justificar_calibracao <id> <justificativa>\n"
            "Ex:   /justificar_calibracao a3b2 Troco não registrado"
        )
        return

    pergunta_id = partes[1].strip()
    justificativa = partes[2].strip()

    pergunta = master_mode_service.registrar_resposta(
        pergunta_id, {"acao": "justificado", "justificativa": justificativa}
    )

    if not pergunta:
        await message.answer(f"❌ ID `{pergunta_id}` não encontrado.", parse_mode="Markdown")
        return

    status = master_mode_service.get_status()
    await message.answer(
        f"✅ Alerta #{pergunta_id} justificado.\nJustificativa: _{justificativa}_\n\n{status}",
        parse_mode="Markdown",
    )


@router.message(Command("processar"))
async def cmd_processar(message: Message, state: FSMContext) -> None:
    user_id = message.from_user.id
    sessao = _sessoes.get(user_id)

    if not sessao or not sessao.imagens_paths:
        await message.answer("⚠️ Nenhuma foto recebida. Envie a foto primeiro.")
        return

    await message.answer("⏳ Processando imagens... aguarde.")
    await _processar_sessao(message, sessao)


# ─── Recebimento de Foto ──────────────────────────────────────────────────────

@router.message(F.photo)
async def receber_foto_generica(message: Message, state: FSMContext) -> None:
    """Handler genérico para fotos - aceita em qualquer estado"""
    if not _autorizado(message.from_user.id):
        logger.warning(f"[FotoGenérica] Usuário {message.from_user.id} não autorizado")
        await message.answer("⛔ Acesso não autorizado.")
        return

    logger.info(f"[FotoGenérica] Foto recebida de {message.from_user.id} ({message.from_user.full_name})")
    
    # Se não há estado, define como aguardando foto
    current_state = await state.get_state()
    if not current_state:
        await state.set_state(FechamentoStates.aguardando_foto)
        logger.info(f"[FotoGenérica] Estado definido como aguardando_foto")

    await receber_foto(message, state)

@router.message(F.photo, FechamentoStates.aguardando_foto)
@router.message(F.photo, FechamentoStates.aguardando_mais_fotos)
async def receber_foto(message: Message, state: FSMContext) -> None:
    if not _autorizado(message.from_user.id):
        return

    user_id = message.from_user.id
    logger.info(f"[ReceberFoto] Processando foto de {user_id} ({message.from_user.full_name})")

    # Cria sessão se não existir
    if user_id not in _sessoes:
        _sessoes[user_id] = ClosingSession(
            frentista_telegram_id=user_id,
            frentista_nome=message.from_user.full_name,
        )
        logger.info(f"[ReceberFoto] Nova sessão criada para {user_id}")

    sessao = _sessoes[user_id]

    try:
        # Baixa a maior resolução disponível
        foto: PhotoSize = message.photo[-1]
        logger.info(f"[ReceberFoto] Baixando foto {foto.file_id}, resolução: {foto.width}x{foto.height}")
        
        file = await message.bot.get_file(foto.file_id)
        file_bytes = await message.bot.download_file(file.file_path)
        img_data = file_bytes.read()
        
        logger.info(f"[ReceberFoto] Foto baixada: {len(img_data)} bytes")

        # Salva no Supabase Storage (path temporário)
        img_path = f"fechamentos/{sessao.id}/{foto.file_id}.jpg"
        sessao.imagens_paths.append(img_path)

        # Processa imediatamente se for foto única
        await state.set_state(FechamentoStates.aguardando_mais_fotos)
        await message.answer(
            f"📷 Foto {len(sessao.imagens_paths)} recebida.\n"
            "Envie mais fotos ou /processar para analisar.",
        )

        # Guarda bytes para processamento
        if not hasattr(sessao, "_fotos_bytes"):
            sessao._fotos_bytes = []  # type: ignore
        sessao._fotos_bytes.append(img_data)  # type: ignore
        
        logger.info(f"[ReceberFoto] Total de fotos na sessão: {len(sessao._fotos_bytes)}")
        
    except Exception as e:
        logger.error(f"[ReceberFoto] Erro ao processar foto: {e}", exc_info=True)
        await message.answer(f"❌ Erro ao processar foto: {e}")


# ─── Processamento Principal ──────────────────────────────────────────────────

async def _processar_sessao(message: Message, sessao: ClosingSession) -> None:
    user_id = message.from_user.id
    fotos_bytes: list[bytes] = getattr(sessao, "_fotos_bytes", [])
    company_id = _get_company_id(user_id)
    
    logger.info(f"[ProcessarSessao] Iniciando para {user_id}, {len(fotos_bytes)} fotos")
    
    if not _pipeline:
        logger.error("[ProcessarSessao] Pipeline não inicializado!")
        await message.answer("❌ Pipeline não inicializado. Entre em contato com o suporte.")
        return

    logger.info(f"[ProcessarSessao] Pipeline OK, processando {len(fotos_bytes)} fotos...")

    # Processa cada foto com o pipeline completo
    for i, img_data in enumerate(fotos_bytes):
        logger.info(f"[ProcessarSessao] Processando foto {i+1}/{len(fotos_bytes)} ({len(img_data)} bytes)")
        try:
            # Usa PipelineService real
            resultado = _pipeline.processar_imagem(
                img_bytes=img_data,
                session_id=sessao.id,
                company_id=company_id,
                frentista_id=user_id,
                frentista_nome=message.from_user.full_name
            )
            
            logger.info(f"[ProcessarSessao] Foto {i+1} processada: {len(resultado.cartoes_pos)} cartões, {len(resultado.notas_caixa)} notas, {len(resultado.perguntas)} perguntas")
            
            # Adiciona transações do pipeline
            sessao.cartoes.extend(resultado.cartoes_pos)
            sessao.especie.extend(resultado.notas_caixa)  # notas_caixa vai para especie
            sessao.perguntas_pendentes.extend(resultado.perguntas)
            
            # Registra perguntas no índice global
            for q in resultado.perguntas:
                _perguntas_ativas[q.id] = q
                
        except Exception as e:
            logger.error("[ProcessarSessao] Erro na imagem %d: %s", i+1, e, exc_info=True)
            await message.answer(f"⚠️ Erro ao processar imagem {i+1}: {e}")

    logger.info(f"[ProcessarSessao] Processamento concluído, enviando resumo...")
    # Envia resumo
    await _enviar_resumo(message, sessao)

    # ── NOVO SISTEMA DE CONFIRMAÇÃO OBRIGATÓRIA ────────────────────────────
    
    # Coleta todos os dados extraídos para confirmação
    extracted_data = {}
    confidence_scores = {}
    
    # Dados dos cartões
    for i, cartao in enumerate(sessao.cartoes):
        prefix = f"cartao_{i}_"
        extracted_data.update({
            f"{prefix}bandeira": cartao.bandeira,
            f"{prefix}modalidade": cartao.modalidade, 
            f"{prefix}valor_brl": cartao.valor_brl,
            f"{prefix}autorizacao": cartao.autorizacao,
            f"{prefix}horario": cartao.horario,
        })
        confidence_scores.update({
            f"{prefix}bandeira": cartao.confianca.get("bandeira", 0.0),
            f"{prefix}modalidade": cartao.confianca.get("modalidade", 0.0),
            f"{prefix}valor_brl": cartao.confianca.get("valor_brl", 0.0),
            f"{prefix}autorizacao": cartao.confianca.get("autorizacao", 0.0),
            f"{prefix}horario": cartao.confianca.get("horario", 0.0),
        })
    
    # Dados de espécie/despesas
    for i, especie in enumerate(sessao.especie):
        prefix = f"especie_{i}_"
        extracted_data[f"{prefix}valor"] = especie.get("valor", 0.0)
        confidence_scores[f"{prefix}valor"] = especie.get("confianca", 0.0)
    
    # Verifica se deve criar confirmação obrigatória
    needs_confirmation = await _check_needs_confirmation(user_id, extracted_data, confidence_scores)
    
    if needs_confirmation:
        logger.info(f"[Confirmation] Criando confirmação obrigatória para sessão {sessao.id}")
        
        # Cria confirmação pendente
        confirmation = await _confirmation.create_pending_confirmation(
            session_id=sessao.id,
            frentista_id=user_id,
            frentista_name=message.from_user.full_name or "Frentista",
            extracted_data=extracted_data,
            confidence_scores=confidence_scores
        )
        
        # Envia ao Master para confirmação
        await _send_confirmation_to_master(message, confirmation)
        
        # Informa o frentista
        await message.answer(
            "⏳ *Dados enviados para validação*\n\n"
            "Seus dados foram processados e enviados ao gestor para confirmação.\n"
            "Você receberá uma notificação quando a validação estiver completa.",
            parse_mode="Markdown"
        )
        return

    # ── Modo Treinador Master: redireciona tudo ao gestor (LEGADO) ─────────
    if master_mode_service.deve_redirecionar(user_id) and sessao.perguntas_pendentes:
        campos_ambiguos = [
            {
                "campo": q.campo_alvo,
                "valor_ocr": q.valor_detectado if hasattr(q, "valor_detectado") else "?",
                "confianca": q.confianca if hasattr(q, "confianca") else 0.0,
                "opcoes": q.opcoes or [],
                "codigo_sugerido": q.codigo_sugerido if hasattr(q, "codigo_sugerido") else "",
            }
            for q in sessao.perguntas_pendentes
        ]

        pergunta_redirect = master_mode_service.criar_pergunta_ambiguidade(
            session_id=sessao.id,
            frentista_telegram_id=user_id,
            frentista_nome=message.from_user.full_name,
            campos_ambiguos=campos_ambiguos,
        )

        # Envia ao Master
        try:
            await message.bot.send_message(
                master_mode_service.master_id,
                pergunta_redirect.mensagem_master,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error("[MasterMode] Falha ao enviar ao Master: %s", e)

        # Frentista recebe mensagem neutra
        await message.answer(
            master_mode_service.mensagem_aguarde_frentista(),
            parse_mode="Markdown",
        )
        return  # interrompe fluxo normal

    # ── Fluxo automático (alta confiança) ──────────────────────────────────
    if sessao.perguntas_pendentes:
        await message.answer(
            f"⚠️ Encontrei *{len(sessao.perguntas_pendentes)} campo(s)* que precisam de confirmação:",
            parse_mode="Markdown",
        )
        for pergunta in sessao.perguntas_pendentes[:5]:  # limita a 5 por vez
            await _enviar_pergunta(message, pergunta)
    else:
        # Sem dúvidas → vai direto para exportação
        total = sessao.total_cartoes()
        await message.answer(
            f"✅ Tudo lido com alta confiança!\n"
            f"💰 Total cartões: *R$ {total:.2f}*\n\n"
            "Deseja exportar para o ERP?",
            parse_mode="Markdown",
            reply_markup=kb_exportar_sessao(sessao.id),
        )


async def _enviar_resumo(message: Message, sessao: ClosingSession) -> None:
    linhas = ["📋 *Resumo do Fechamento*\n"]
    for i, t in enumerate(sessao.cartoes, 1):
        conf_min = min(t.confianca.values()) if t.confianca else 0
        status_icon = "✅" if conf_min >= 0.75 else "⚠️"
        linhas.append(
            f"{status_icon} *{i}.* {t.bandeira or '?'} {t.modalidade or '?'} "
            f"— R$ {t.valor_brl:.2f} | {t.horario} | Auth: {t.autorizacao}"
        )

    if not sessao.cartoes:
        linhas.append("_Nenhum cartão detectado._")

    await message.answer("\n".join(linhas), parse_mode="Markdown")


async def _enviar_pergunta(message: Message, pergunta: AmbiguityQuestion) -> None:
    texto = f"❓ *{pergunta.question_type.value}*\n{pergunta.pergunta_texto}"

    if pergunta.opcoes:
        kb = kb_opcoes_livres(pergunta.id, pergunta.opcoes)
    else:
        kb = None

    await message.answer(texto, parse_mode="Markdown", reply_markup=kb)


# ─── Callbacks ───────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("answer:"))
async def cb_resposta(callback: CallbackQuery) -> None:
    _, question_id, valor = callback.data.split(":", 2)
    pergunta = _perguntas_ativas.get(question_id)

    if not pergunta:
        await callback.answer("Pergunta não encontrada.")
        return

    pergunta.responder(valor)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(f"✅ Registrado: *{valor}*", parse_mode="Markdown")

    # Aplica resposta na transação e aprende
    await _aplicar_resposta(callback, pergunta, valor)
    await callback.answer()


@router.callback_query(F.data.startswith("confirm:"))
async def cb_confirmar(callback: CallbackQuery) -> None:
    transaction_id = callback.data.split(":")[1]
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)

    if sessao:
        for t in sessao.cartoes:
            if t.id == transaction_id:
                t.status = TransactionStatus.CONFIRMADO
                break

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("✅ Transação confirmada.")
    await callback.answer()


@router.callback_query(F.data.startswith("reject:"))
async def cb_rejeitar(callback: CallbackQuery) -> None:
    transaction_id = callback.data.split(":")[1]
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)

    if sessao:
        for t in sessao.cartoes:
            if t.id == transaction_id:
                t.status = TransactionStatus.REJEITADO
                break

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("❌ Transação cancelada.")
    await callback.answer()


@router.callback_query(F.data.startswith("export:"))
async def cb_exportar(callback: CallbackQuery) -> None:
    session_id = callback.data.split(":")[1]
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)

    if not sessao or sessao.id != session_id:
        await callback.answer("Sessão não encontrada.")
        return

    if sessao.tem_perguntas_abertas():
        await callback.message.answer(
            "⚠️ Ainda há perguntas abertas. Responda antes de exportar."
        )
        await callback.answer()
        return

    # Exporta via ERP Service
    payload = await _erp.gerar_payload(sessao)
    sessao.erp_payload = payload
    sessao.status = TransactionStatus.EXPORTADO
    sessao.exportado_em = datetime.utcnow()

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"🚀 *Exportado com sucesso!*\n"
        f"Sessão: `{sessao.id}`\n"
        f"Cartões: {len(sessao.cartoes)}\n"
        f"Total: R$ {sessao.total_cartoes():.2f}",
        parse_mode="Markdown",
    )
    await callback.answer()

    # Limpa sessão da memória
    del _sessoes[user_id]


# ─── Input Manual ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("manual:"))
async def cb_manual(callback: CallbackQuery, state: FSMContext) -> None:
    question_id = callback.data.split(":")[1]
    pergunta = _perguntas_ativas.get(question_id)
    if not pergunta:
        await callback.answer("Pergunta expirada.")
        return

    _aguardando_manual[callback.from_user.id] = (question_id, pergunta.campo_alvo)
    await state.set_state(FechamentoStates.aguardando_input_manual)
    await callback.message.answer(
        f"✍️ Digite o valor para *{pergunta.campo_alvo}*:", parse_mode="Markdown"
    )
    await callback.answer()


@router.message(FechamentoStates.aguardando_input_manual)
async def receber_input_manual(message: Message, state: FSMContext) -> None:
    user_id = message.from_user.id
    if user_id not in _aguardando_manual:
        return

    question_id, campo = _aguardando_manual.pop(user_id)
    pergunta = _perguntas_ativas.get(question_id)

    if pergunta:
        pergunta.responder(message.text.strip())
        await _aplicar_resposta(message, pergunta, message.text.strip())

    await state.set_state(FechamentoStates.respondendo_perguntas)
    await message.answer(f"✅ Registrado: *{message.text.strip()}*", parse_mode="Markdown")


# ─── Divergência ─────────────────────────────────────────────────────────────

async def verificar_divergencia(
    message: Message, sessao: ClosingSession, valor_esperado: float
) -> None:
    """
    Regra: divergência > R$ 10,00 exige justificativa.
    Em MODO_CALIBRACAO: alerta vai ao Master, frentista recebe mensagem neutra.
    """
    divergencia = abs(sessao.total_cartoes() - valor_esperado)
    sessao.divergencia_brl = divergencia

    if divergencia <= settings.DIVERGENCE_THRESHOLD_BRL:
        return

    alerta_texto = (
        f"🚨 *DIVERGÊNCIA DE R$ {divergencia:.2f}*\n"
        f"Prestado: R$ {sessao.total_cartoes():.2f} | "
        f"Esperado: R$ {valor_esperado:.2f}\n"
        f"Diferença acima do threshold de R$ {settings.DIVERGENCE_THRESHOLD_BRL:.0f}."
    )

    # Modo Calibração: redireciona ao Master
    if master_mode_service.deve_redirecionar(message.from_user.id):
        pergunta_redirect = master_mode_service.criar_alerta_critico_master(
            session_id=sessao.id,
            frentista_telegram_id=message.from_user.id,
            frentista_nome=message.from_user.full_name,
            alerta_mensagem=alerta_texto,
        )
        try:
            await message.bot.send_message(
                master_mode_service.master_id,
                pergunta_redirect.mensagem_master,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error("[MasterMode] Falha ao enviar alerta ao Master: %s", e)

        await message.answer(
            master_mode_service.mensagem_aguarde_frentista(),
            parse_mode="Markdown",
        )
        return

    # Fluxo normal: pergunta ao próprio frentista
    await message.answer(
        alerta_texto + "\n\nPor favor, explique o motivo:",
        parse_mode="Markdown",
    )


# ─── Aplicação de Resposta + Aprendizado ─────────────────────────────────────

async def _aplicar_resposta(
    source: Message | CallbackQuery,
    pergunta: AmbiguityQuestion,
    valor: str,
) -> None:
    """Aplica a resposta do frentista na transação e aciona aprendizado."""
    user_id = (
        source.from_user.id
        if isinstance(source, (Message, CallbackQuery))
        else None
    )

    user_id_real = (
        source.from_user.id if hasattr(source, "from_user") else None
    )

    sessao = _sessoes.get(user_id_real) if user_id_real else None
    if not sessao:
        return

    # Encontra a transação e aplica o campo corrigido
    for t in sessao.cartoes:
        if t.id == pergunta.transaction_id:
            valor_original = getattr(t, pergunta.campo_alvo, None)

            if pergunta.campo_alvo == "valor_brl":
                try:
                    t.valor_brl = float(valor.replace(",", "."))
                except ValueError:
                    pass
            elif pergunta.campo_alvo == "bandeira":
                t.bandeira = valor
                t.codigo_conta = _classifier.classificar_bandeira_modalidade(
                    t.bandeira, t.modalidade
                )
            elif pergunta.campo_alvo == "modalidade":
                t.modalidade = valor
                t.codigo_conta = _classifier.classificar_bandeira_modalidade(
                    t.bandeira, t.modalidade
                )
            elif pergunta.campo_alvo == "horario":
                t.horario_raw = valor

            t.status = TransactionStatus.CORRIGIDO

            # Aprende se houve correção real
            if valor_original and str(valor_original) != valor and _learning:
                await _learning.salvar_decisao(
                    texto_detectado=str(valor_original),
                    codigo_sugerido=str(valor_original),
                    codigo_correto=valor,
                    campo=pergunta.campo_alvo,
                    frentista_id=user_id_real,
                )
            break


# ─── Handlers de Voz ─────────────────────────────────────────────────────────
#
# Suportados:
#   F.voice  → mensagem de voz gravada no Telegram (.ogg OPUS)
#   F.audio  → arquivo de áudio enviado manualmente (.mp3/.wav/.ogg)
#
# Fluxo:
#   1. Download dos bytes do arquivo
#   2. VoiceProcessor: OGG → WAV → Whisper → texto
#   3. IntentParser: texto → intenção + entidades
#   4. Despacho por tipo de intenção:
#      a. Comando direto → executa imediatamente
#      b. Contexto (dica de ouro) → registra no GoldHintProcessor para próximo OCR
#   5. Log de auditoria (quem autorizou via voz)
#   6. Se MODO_CALIBRACAO + alerta crítico → envia TTS ao Master

@router.message(F.voice)
@router.message(F.audio)
async def receber_audio(message: Message, state: FSMContext) -> None:
    """Handler principal para mensagens de voz e áudio."""
    if not _autorizado(message.from_user.id):
        return

    user_id = message.from_user.id
    sessao = _sessoes.get(user_id)

    await message.answer("🎙️ Processando áudio...")

    # ── 1. Download dos bytes ──────────────────────────────────────────────
    try:
        if message.voice:
            file_id = message.voice.file_id
        else:
            file_id = message.audio.file_id

        file = await message.bot.get_file(file_id)
        file_bytes_io = await message.bot.download_file(file.file_path)
        ogg_bytes = file_bytes_io.read()
    except Exception as e:
        logger.error("[VoiceHandler] Erro no download do áudio: %s", e)
        await message.answer("❌ Não consegui baixar o áudio. Tente novamente.")
        return

    # ── 2. Transcrição via Whisper ─────────────────────────────────────────
    try:
        resultado = await _voice_processor.processar(
            ogg_bytes,
            session_id=sessao.id if sessao else None,
            frentista_telegram_id=user_id,
        )
    except VoiceProcessorError as e:
        logger.error("[VoiceHandler] Falha na transcrição: %s", e)
        await message.answer("❌ Não consegui transcrever o áudio. Tente digitar o comando.")
        return

    texto = resultado.texto
    conf = resultado.confianca

    logger.info(
        "[VoiceHandler] Transcrição: '%s' (conf=%.0f%%) | frentista=%d",
        texto, conf * 100, user_id,
    )

    # Baixa confiança → avisa mas continua
    if conf < 0.45:
        await message.answer(
            f"⚠️ Áudio pouco claro (conf: {conf:.0%}). Ouvi: _{texto}_\n"
            "Se estiver errado, pode digitar o comando.",
            parse_mode="Markdown",
        )

    # ── 3. Extração de intenção ────────────────────────────────────────────
    intencao = _intent_parser.parse(texto)

    # ── 4. Log de auditoria ────────────────────────────────────────────────
    logger.info(
        "[VoiceAudit] user=%d session=%s intencao=%s conf=%.0f%% texto='%s'",
        user_id,
        sessao.id if sessao else "N/A",
        intencao.tipo.value,
        intencao.confianca * 100,
        texto,
    )

    # ── 5. Despacho por tipo de intenção ───────────────────────────────────

    # 5a. CONFIRMAR
    if intencao.tipo == TipoIntencao.CONFIRMAR:
        await _voz_confirmar(message, sessao)

    # 5b. LANÇAR COMO VALE
    elif intencao.tipo == TipoIntencao.LANCAR_COMO_VALE:
        await _voz_lancar_vale(message, sessao)

    # 5c. MUDAR BANDEIRA
    elif intencao.tipo == TipoIntencao.MUDAR_BANDEIRA:
        bandeira = intencao.entidades.bandeiras[0] if intencao.entidades.bandeiras else None
        await _voz_mudar_bandeira(message, sessao, bandeira)

    # 5d. CORRIGIR VALOR
    elif intencao.tipo == TipoIntencao.CORRIGIR_VALOR:
        valor = intencao.entidades.valores_brl[0] if intencao.entidades.valores_brl else None
        await _voz_corrigir_valor(message, sessao, valor)

    # 5e. EXPORTAR
    elif intencao.tipo == TipoIntencao.EXPORTAR:
        await _voz_exportar(message, sessao)

    # 5f. CONTEXTO (Dica de Ouro) → registra hint para próximo OCR
    elif intencao.tipo in (
        TipoIntencao.CONTEXTO_PESSOA,
        TipoIntencao.CONTEXTO_BANDEIRA,
        TipoIntencao.CONTEXTO_VALOR,
    ):
        await _voz_registrar_hint(message, sessao, intencao, texto)

    else:
        await message.answer(
            f"🎙️ Ouvi: _{texto}_\n"
            "Não reconheci nenhum comando. Comandos disponíveis:\n"
            "• _Confirmar lançamento_\n"
            "• _Mudar para [bandeira]_\n"
            "• _Lançar como Vale_\n"
            "• _Corrigir valor [quantia]_",
            parse_mode="Markdown",
        )


# ─── Ações de voz ────────────────────────────────────────────────────────────

async def _voz_confirmar(message: Message, sessao: Optional[object]) -> None:
    if not sessao:
        await message.answer("⚠️ Nenhuma sessão ativa para confirmar.")
        return
    # Confirma todas as transações pendentes
    confirmadas = 0
    for t in sessao.cartoes:  # type: ignore
        if t.status not in (TransactionStatus.CONFIRMADO, TransactionStatus.EXPORTADO):
            t.status = TransactionStatus.CONFIRMADO
            confirmadas += 1
    await message.answer(
        f"✅ *{confirmadas} lançamento(s) confirmado(s) por voz.*\n"
        f"_Autorizado por: {message.from_user.full_name}_",
        parse_mode="Markdown",
    )
    # TTS de confirmação
    if _tts:
        try:
            tts_res = await _tts.confirmar_lancamento(
                "cartões", getattr(sessao, "total_cartoes", lambda: 0)()
            )
            await message.bot.send_voice(
                message.chat.id,
                voice=tts_res.audio_bytes,
            )
        except Exception as e:
            logger.warning("[TTS] Falha no envio de áudio: %s", e)


async def _voz_lancar_vale(message: Message, sessao: Optional[object]) -> None:
    if not sessao:
        await message.answer("⚠️ Nenhuma sessão ativa.")
        return
    # Marca o último cartão pendente como Vale
    for t in reversed(sessao.cartoes):  # type: ignore
        if t.status == TransactionStatus.PENDENTE:
            t.codigo_conta = "2.03.02"  # Vale genérico → RH
            t.bandeira = "VALE"
            t.status = TransactionStatus.CORRIGIDO
            await message.answer(
                f"✅ *Lançado como Vale (RH)*\n"
                f"Transação: `{t.id[:8]}` | Valor: R$ {t.valor_brl:.2f}\n"
                f"_Autorizado por voz: {message.from_user.full_name}_",
                parse_mode="Markdown",
            )
            return
    await message.answer("⚠️ Nenhuma transação pendente para lançar como Vale.")


async def _voz_mudar_bandeira(
    message: Message, sessao: Optional[object], bandeira: Optional[str]
) -> None:
    if not sessao or not bandeira:
        await message.answer("⚠️ Não identifiquei a bandeira. Diga: _Mudar para Elo Débito_")
        return

    from services.gateway_selector import GatewaySelector
    resolucao = GatewaySelector.por_texto(bandeira)

    # Aplica na última transação pendente
    for t in reversed(sessao.cartoes):  # type: ignore
        if t.status not in (TransactionStatus.CONFIRMADO, TransactionStatus.EXPORTADO):
            t.bandeira = resolucao.descricao_oficial
            t.codigo_conta = resolucao.codigo_conta
            t.status = TransactionStatus.CORRIGIDO
            await message.answer(
                f"✅ *Bandeira alterada por voz*\n"
                f"Transação: `{t.id[:8]}`\n"
                f"→ {resolucao.descricao_oficial} (Ref {resolucao.ref}) | conta {resolucao.codigo_conta}\n"
                f"_Autorizado: {message.from_user.full_name}_",
                parse_mode="Markdown",
            )
            return
    await message.answer("⚠️ Nenhuma transação disponível para alterar a bandeira.")


async def _voz_corrigir_valor(
    message: Message, sessao: Optional[object], valor: Optional[float]
) -> None:
    if not sessao or valor is None:
        await message.answer("⚠️ Não identifiquei o valor. Diga: _Corrigir valor 150 reais_")
        return

    for t in reversed(sessao.cartoes):  # type: ignore
        if t.status not in (TransactionStatus.CONFIRMADO, TransactionStatus.EXPORTADO):
            valor_anterior = t.valor_brl
            t.valor_brl = valor
            t.status = TransactionStatus.CORRIGIDO
            await message.answer(
                f"✅ *Valor corrigido por voz*\n"
                f"Transação: `{t.id[:8]}`\n"
                f"R$ {valor_anterior:.2f} → R$ {valor:.2f}\n"
                f"_Autorizado: {message.from_user.full_name}_",
                parse_mode="Markdown",
            )
            return
    await message.answer("⚠️ Nenhuma transação disponível para corrigir o valor.")


async def _voz_exportar(message: Message, sessao: Optional[object]) -> None:
    if not sessao:
        await message.answer("⚠️ Nenhuma sessão ativa para exportar.")
        return
    if getattr(sessao, "tem_perguntas_abertas", lambda: False)():
        await message.answer("⚠️ Há perguntas abertas. Responda antes de exportar.")
        return
    await message.answer(
        f"🚀 Exportação iniciada por comando de voz.\n"
        f"_Autorizado: {message.from_user.full_name}_",
        parse_mode="Markdown",
    )
    # Delega ao fluxo normal de exportação
    if _erp and sessao:
        try:
            payload = await _erp.gerar_payload(sessao)
            sessao.erp_payload = payload  # type: ignore
            sessao.status = TransactionStatus.EXPORTADO  # type: ignore
        except Exception as e:
            logger.error("[VoiceExport] Erro: %s", e)


async def _voz_registrar_hint(
    message: Message,
    sessao: Optional[object],
    intencao,
    texto: str,
) -> None:
    """Registra uma Dica de Ouro no GoldHintProcessor para o próximo OCR."""
    session_id = sessao.id if sessao else f"pre_{message.from_user.id}"  # type: ignore

    hint = gold_hint_processor.registrar_transcricao(
        session_id=session_id,
        frentista_telegram_id=message.from_user.id,
        texto_transcrito=texto,
    )

    if hint:
        partes = []
        if hint.pessoa:
            partes.append(f"👤 Pessoa: *{hint.pessoa}* → conta `{hint.conta_sugerida}`")
        if hint.bandeira:
            partes.append(f"💳 Bandeira: *{hint.bandeira}* (Ref {hint.ref_gateway})")
        if hint.valores_brl:
            vals = ", ".join(f"R$ {v:.2f}" for v in hint.valores_brl)
            partes.append(f"💰 Valor(es): {vals}")

        await message.answer(
            "🥇 *Dica de Ouro registrada!*\n"
            "Será usada como contexto para a próxima foto.\n\n"
            + "\n".join(partes),
            parse_mode="Markdown",
        )

        # No MODO_CALIBRACAO: envia TTS ao Master informando o hint
        if master_mode_service.ativo and _tts:
            try:
                texto_tts = (
                    f"Márcio, o frentista {message.from_user.full_name or 'desconhecido'} "
                    f"disse: {texto}. Dica registrada para o próximo OCR."
                )
                tts_res = await _tts.sintetizar(texto_tts)
                await message.bot.send_voice(
                    master_mode_service.master_id,
                    voice=tts_res.audio_bytes,
                )
            except Exception as e:
                logger.warning("[TTS-Master] Falha no envio de TTS ao Master: %s", e)
    else:
        await message.answer(
            f"🎙️ Ouvi: _{texto}_\n"
            "Não encontrei informação útil para guardar como dica.",
            parse_mode="Markdown",
        )


# ═══════════════════════════════════════════════════════════════════════════════
# HANDLERS DE CONTINGÊNCIA
# ═══════════════════════════════════════════════════════════════════════════════
#
# Callback prefixes:
#   audit:<transaction_id>          → escala transação para Master
#   audit_session:<session_id>      → escala sessão inteira (divergência)
#   postit:<transaction_id>         → salva como Não Identificado
#   closeup:<transaction_id>        → solicita foto de close
#   explain_audio:<session_id>      → explica divergência por voz
#   pred_confirm:<tid>:<conta>      → confirma sugestão preditiva
#   pred_reject:<tid>               → rejeita sugestão preditiva
#   resolve_auditoria:<item_id>     → Master resolve auditoria pendente
#   resolve_postit:<postit_id>      → Master resolve post-it
#   dismiss_postit:<postit_id>      → Master ignora post-it


@router.callback_query(F.data.startswith("audit:"))
async def cb_escalar_transacao(callback: CallbackQuery, state: FSMContext) -> None:
    """Frentista escalou uma transação específica para auditoria do Master."""
    transaction_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)
    company_id = _get_company_id(user_id)

    # Marca a transação como PENDENTE_AUDITORIA
    campo_suspeito = []
    if sessao:
        for t in sessao.cartoes:
            if t.id == transaction_id:
                t.status = TransactionStatus.PENDENTE_AUDITORIA
                campo_suspeito = [
                    {
                        "campo": k,
                        "valor_lido": str(v),
                        "confianca": t.confianca.get(k, 0.0),
                    }
                    for k, v in {
                        "bandeira": t.bandeira,
                        "valor_brl": t.valor_brl,
                        "horario": t.horario,
                    }.items()
                    if v is not None
                ]
                break

    item = contingency_service.escalar_para_master(
        session_id=sessao.id if sessao else "N/A",
        company_id=company_id,
        frentista_telegram_id=user_id,
        frentista_nome=callback.from_user.full_name,
        transaction_id=transaction_id,
        campos_suspeitos=campo_suspeito,
        motivo="SOLICITADO_PELO_FRENTISTA",
    )

    # Envia ao Master
    if master_mode_service.master_id:
        try:
            await callback.bot.send_message(
                master_mode_service.master_id,
                item.mensagem_master,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error("[Contingency] Falha ao notificar Master: %s", e)

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"🚩 *Transação escalada para auditoria do Master.*\n"
        f"ID da auditoria: `{item.id}`\n"
        "O lançamento ficará como _Pendente de Auditoria_ até o gestor resolver.",
        parse_mode="Markdown",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("audit_session:"))
async def cb_escalar_sessao(callback: CallbackQuery) -> None:
    """Escala a sessão inteira (usada quando há divergência de caixa)."""
    session_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id
    company_id = _get_company_id(user_id)
    sessao = _sessoes.get(user_id)

    item = contingency_service.escalar_para_master(
        session_id=session_id,
        company_id=company_id,
        frentista_telegram_id=user_id,
        frentista_nome=callback.from_user.full_name,
        transaction_id=None,
        campos_suspeitos=[],
        motivo="DIVERGENCIA_CAIXA_ESCALADA",
    )

    if master_mode_service.master_id:
        try:
            await callback.bot.send_message(
                master_mode_service.master_id,
                item.mensagem_master,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error("[Contingency] Falha ao notificar Master: %s", e)

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"🚩 *Sessão escalada para auditoria.*\n"
        "O gestor será notificado para resolver a divergência.",
        parse_mode="Markdown",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("postit:"))
async def cb_postit(callback: CallbackQuery) -> None:
    """Salva transação como 'Não Identificado' (post-it digital)."""
    transaction_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id
    company_id = _get_company_id(user_id)
    sessao = _sessoes.get(user_id)
    session_id = sessao.id if sessao else "N/A"

    # Marca a transação
    campo_afetado = "valor_brl"
    if sessao:
        for t in sessao.cartoes:
            if t.id == transaction_id:
                t.status = TransactionStatus.NAO_IDENTIFICADO
                campo_afetado = next(
                    (k for k, v in t.confianca.items() if v < 0.5),
                    "valor_brl",
                )
                break

    postit = contingency_service.criar_postit(
        session_id=session_id,
        company_id=company_id,
        campo=campo_afetado,
        transaction_id=transaction_id,
    )

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"📝 *Salvo como Não Identificado*\n"
        f"ID do post-it: `{postit.id}`\n"
        "O fechamento continua normalmente. O Master resolverá depois.",
        parse_mode="Markdown",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("closeup:"))
async def cb_solicitar_closeup(callback: CallbackQuery, state: FSMContext) -> None:
    """Solicita foto de close-up do campo borrado."""
    transaction_id = callback.data.split(":", 1)[1]

    # Armazena qual transação aguarda o close-up
    await state.update_data(aguardando_closeup_tid=transaction_id)
    await state.set_state(FechamentoStates.aguardando_foto)

    texto = (
        "📸 *Foto de close-up necessária*\n\n"
        "Tire uma foto bem perto apenas do campo que não ficou claro.\n"
        "Boa iluminação e foto estável ajudam muito!"
    )
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(texto, parse_mode="Markdown")

    # TTS se disponível
    if _tts:
        try:
            audio_res = await _tts.sintetizar(
                "Por favor, tire uma foto de perto apenas do campo que não ficou claro."
            )
            await callback.bot.send_voice(callback.message.chat.id, voice=audio_res.audio_bytes)
        except Exception as e:
            logger.warning("[TTS] Falha no closeup: %s", e)

    await callback.answer()


@router.callback_query(F.data.startswith("explain_audio:"))
async def cb_explicar_audio(callback: CallbackQuery) -> None:
    """
    Botão [EXPLICAR POR ÁUDIO] — TTS narra a divergência ao frentista.
    """
    session_id = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)

    if not sessao:
        await callback.answer("Sessão não encontrada.")
        return

    soma = sessao.total_cartoes() if hasattr(sessao, "total_cartoes") else 0.0
    total_vendas = getattr(sessao, "total_vendas_esperado", 0.0)
    diferenca = soma - total_vendas

    texto_tts = contingency_service.explicar_divergencia_audio(
        nome_frentista=callback.from_user.first_name or "frentista",
        soma_prestado=soma,
        total_vendas=total_vendas,
        diferenca=diferenca,
    )

    if _tts:
        try:
            audio_res = await _tts.sintetizar(texto_tts)
            await callback.bot.send_voice(callback.message.chat.id, voice=audio_res.audio_bytes)
        except Exception as e:
            logger.warning("[TTS] Falha na explicação: %s", e)
            await callback.message.answer(f"🔊 _{texto_tts}_", parse_mode="Markdown")
    else:
        await callback.message.answer(f"🔊 _{texto_tts}_", parse_mode="Markdown")

    await callback.answer()


@router.callback_query(F.data.startswith("pred_confirm:"))
async def cb_pred_confirm(callback: CallbackQuery) -> None:
    """Master/frentista confirmou a sugestão preditiva."""
    partes = callback.data.split(":")
    transaction_id = partes[1]
    conta_sugerida = partes[2] if len(partes) > 2 else ""
    user_id = callback.from_user.id
    sessao = _sessoes.get(user_id)

    if sessao and conta_sugerida:
        for t in sessao.cartoes:
            if t.id == transaction_id:
                t.codigo_conta = conta_sugerida
                t.status = TransactionStatus.CONFIRMADO
                break

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        f"✅ Sugestão confirmada. Conta `{conta_sugerida}` aplicada.",
        parse_mode="Markdown",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("pred_reject:"))
async def cb_pred_reject(callback: CallbackQuery, state: FSMContext) -> None:
    """Frentista rejeitou a sugestão preditiva → pede digitação manual."""
    transaction_id = callback.data.split(":", 1)[1]
    _aguardando_manual[callback.from_user.id] = (transaction_id, "codigo_conta")
    await state.set_state(FechamentoStates.aguardando_input_manual)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        "✍️ Ok. Digite o nome ou código correto para este lançamento:",
    )
    await callback.answer()


# ─── Comandos Master para resolver contingências ──────────────────────────────

@router.message(Command("resolver_auditoria"))
async def cmd_resolver_auditoria(message: Message) -> None:
    """
    Master resolve um item de auditoria.
    Uso: /resolver_auditoria <id> <campo>=<valor>
    """
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=2)
    if len(partes) < 3 or "=" not in partes[2]:
        await message.answer("Uso: /resolver_auditoria <id> <campo>=<valor>")
        return

    item_id = partes[1].strip()
    campo, _, valor = partes[2].strip().partition("=")

    item = contingency_service.resolver_auditoria(
        item_id, {"campo": campo.strip(), "valor": valor.strip()}
    )
    if not item:
        await message.answer(f"❌ Auditoria `{item_id}` não encontrada.", parse_mode="Markdown")
        return

    # Notifica o frentista
    try:
        await message.bot.send_message(
            item.frentista_telegram_id,
            f"✅ *Auditoria #{item_id} resolvida pelo gestor.*\n"
            f"Campo *{campo}* → `{valor}`\n"
            f"Sessão: `{item.session_id}`",
            parse_mode="Markdown",
        )
    except Exception as e:
        logger.warning("[Contingency] Falha ao notificar frentista: %s", e)

    await message.answer(
        f"✅ Auditoria `{item_id}` resolvida: {campo}={valor}",
        parse_mode="Markdown",
    )


@router.message(Command("ignorar_auditoria"))
async def cmd_ignorar_auditoria(message: Message) -> None:
    """Ignora uma auditoria pendente sem resolver."""
    if message.from_user.id != settings.MASTER_TELEGRAM_ID:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=1)
    if len(partes) < 2:
        await message.answer("Uso: /ignorar_auditoria <id>")
        return

    item_id = partes[1].strip()
    success = contingency_service.ignore_audit_item(item_id)

    if success:
        await message.answer(f"✅ Auditoria `{item_id}` ignorada.", parse_mode="Markdown")
    else:
        await message.answer(f"❌ ID `{item_id}` não encontrado.", parse_mode="Markdown")


# ── FUNÇÕES AUXILIARES DO SISTEMA DE CONFIRMAÇÃO ───────────────────────────

async def _check_needs_confirmation(
    frentista_id: int,
    extracted_data: dict[str, any],
    confidence_scores: dict[str, float]
) -> bool:
    """
    Verifica se os dados extraídos precisam de confirmação do master.
    Usa o sistema de aprendizado para decidir.
    """
    if not _confirmation:
        return True  # Default: sempre confirmar se serviço não disponível
    
    needs_confirmation = False
    
    # Verifica cada campo extraído
    for field_name, value in extracted_data.items():
        confidence = confidence_scores.get(field_name, 0.0)
        
        # Mapeia campo para tipo
        field_type = _map_field_name_to_type(field_name)
        
        # Verifica se deve perguntar
        should_ask = await _confirmation.should_ask_confirmation(
            frentista_id=frentista_id,
            field_type=field_type,
            confidence=confidence,
            extracted_value=str(value)
        )
        
        if should_ask:
            needs_confirmation = True
            logger.debug(f"[Confirmation] Campo {field_name} precisa confirmação: {value} (conf: {confidence})")
    
    return needs_confirmation


async def _send_confirmation_to_master(message: Message, confirmation) -> None:
    """Envia confirmação pendente para o usuário master."""
    if not _confirmation:
        logger.error("[Confirmation] ConfirmationService não disponível")
        return
    
    master_id = settings.MASTER_TELEGRAM_ID
    if not master_id:
        logger.error("[Confirmation] TELEGRAM_MASTER_ID não configurado")
        return
    
    # Formata mensagem para o master
    confirmation_text = _confirmation.format_confirmation_message(confirmation)
    
    try:
        await message.bot.send_message(
            chat_id=master_id,
            text=confirmation_text,
            parse_mode="Markdown",
            reply_markup=kb_master_confirmation(confirmation.id)
        )
        logger.info(f"[Confirmation] Enviado ao master: {confirmation.id}")
    except Exception as e:
        logger.error(f"[Confirmation] Falha ao enviar ao master: {e}")


def _map_field_name_to_type(field_name: str) -> FieldType:
    """Mapeia nome do campo para FieldType."""
    mapping = {
        # Cartões
        "bandeira": FieldType.BANDEIRAS_CARTAO,
        "valor_brl": FieldType.VALORES,
        "horario": FieldType.HORARIOS,
        "autorizacao": FieldType.AUTORIZACOES,
        
        # Funcionários  
        "nome_funcionario": FieldType.NOMES_FUNCIONARIOS,
        "caligrafia": FieldType.CALIGRAFIA,
        
        # Despesas
        "tipo_despesa": FieldType.DESPESAS,
        "valor_despesa": FieldType.DESPESAS,
        "descricao_despesa": FieldType.DESPESAS,
    }
    
    # Verifica se o campo contém alguma palavra-chave
    for key, field_type in mapping.items():
        if key in field_name.lower():
            return field_type
    
    return FieldType.CALIGRAFIA  # Default


# ── HANDLERS DO SISTEMA DE CONFIRMAÇÃO ────────────────────────────────────

@router.callback_query(F.data.startswith("master_confirm:"))
async def cb_master_confirm(callback: CallbackQuery) -> None:
    """Master confirma todos os dados extraídos."""
    confirmation_id = callback.data.split(":", 1)[1]
    
    if callback.from_user.id != settings.MASTER_TELEGRAM_ID:
        await callback.answer("⛔ Apenas o gestor pode confirmar.", show_alert=True)
        return
    
    if not _confirmation:
        await callback.answer("❌ Serviço de confirmação indisponível.", show_alert=True)
        return
    
    success = await _confirmation.process_confirmation(
        confirmation_id=confirmation_id,
        action="confirm",
        confirmed_by=callback.from_user.id
    )
    
    if success:
        await callback.message.edit_text(
            f"✅ *Confirmação Processada*\n\n"
            f"Dados confirmados pelo gestor em {datetime.now().strftime('%H:%M')}.\n"
            f"Sistema está aprendendo com esta confirmação.",
            parse_mode="Markdown"
        )
        
        # Notifica o frentista
        confirmation = await _confirmation.get_pending_confirmation(confirmation_id)
        if confirmation:
            try:
                await callback.bot.send_message(
                    confirmation.frentista_id,
                    f"✅ *Dados Confirmados*\n\n"
                    f"Seus dados de fechamento foram validados e aprovados pelo gestor.\n"
                    f"Processamento pode continuar automaticamente.",
                    parse_mode="Markdown"
                )
            except Exception as e:
                logger.error(f"[Confirmation] Erro ao notificar frentista: {e}")
    else:
        await callback.answer("❌ Erro ao processar confirmação.", show_alert=True)
    
    await callback.answer()


@router.callback_query(F.data.startswith("master_reject:"))
async def cb_master_reject(callback: CallbackQuery) -> None:
    """Master rejeita os dados extraídos."""
    confirmation_id = callback.data.split(":", 1)[1]
    
    if callback.from_user.id != settings.MASTER_TELEGRAM_ID:
        await callback.answer("⛔ Apenas o gestor pode rejeitar.", show_alert=True)
        return
    
    if not _confirmation:
        await callback.answer("❌ Serviço de confirmação indisponível.", show_alert=True)
        return
    
    success = await _confirmation.process_confirmation(
        confirmation_id=confirmation_id,
        action="reject",
        confirmed_by=callback.from_user.id
    )
    
    if success:
        await callback.message.edit_text(
            f"❌ *Confirmação Rejeitada*\n\n"
            f"Dados rejeitados pelo gestor em {datetime.now().strftime('%H:%M')}.\n"
            f"Frentista será notificado para reenvio.",
            parse_mode="Markdown"
        )
        
        # Notifica o frentista
        confirmation = await _confirmation.get_pending_confirmation(confirmation_id)
        if confirmation:
            try:
                await callback.bot.send_message(
                    confirmation.frentista_id,
                    f"❌ *Dados Rejeitados*\n\n"
                    f"Seus dados de fechamento foram rejeitados pelo gestor.\n"
                    f"Por favor, tire novas fotos e reenvie.",
                    parse_mode="Markdown"
                )
            except Exception as e:
                logger.error(f"[Confirmation] Erro ao notificar frentista: {e}")
    else:
        await callback.answer("❌ Erro ao processar rejeição.", show_alert=True)
    
    await callback.answer()


@router.callback_query(F.data.startswith("master_correct:"))
async def cb_master_correct(callback: CallbackQuery) -> None:
    """Master inicia processo de correção."""
    confirmation_id = callback.data.split(":", 1)[1]
    
    if callback.from_user.id != settings.MASTER_TELEGRAM_ID:
        await callback.answer("⛔ Apenas o gestor pode corrigir.", show_alert=True)
        return
    
    if not _confirmation:
        await callback.answer("❌ Serviço de confirmação indisponível.", show_alert=True)
        return
    
    confirmation = await _confirmation.get_pending_confirmation(confirmation_id)
    if not confirmation:
        await callback.answer("❌ Confirmação não encontrada.", show_alert=True)
        return
    
    # Mostra menu de correção
    await callback.message.edit_text(
        f"✏️ *Correção de Campos*\n\n"
        f"Selecione qual campo deseja corrigir:\n"
        f"Frentista: {confirmation.frentista_name}",
        parse_mode="Markdown",
        reply_markup=kb_correction_menu(confirmation_id, confirmation.extracted_data)
    )
    
    await callback.answer()


@router.callback_query(F.data.startswith("correct_field:"))
async def cb_correct_field(callback: CallbackQuery) -> None:
    """Inicia correção de um campo específico."""
    parts = callback.data.split(":", 2)
    if len(parts) < 3:
        await callback.answer("❌ Dados inválidos.", show_alert=True)
        return
    
    confirmation_id, field_name = parts[1], parts[2]
    
    if callback.from_user.id != settings.MASTER_TELEGRAM_ID:
        await callback.answer("⛔ Apenas o gestor pode corrigir.", show_alert=True)
        return
    
    confirmation = await _confirmation.get_pending_confirmation(confirmation_id)
    if not confirmation:
        await callback.answer("❌ Confirmação não encontrada.", show_alert=True)
        return
    
    current_value = confirmation.extracted_data.get(field_name, "")
    
    await callback.message.edit_text(
        f"✏️ *Corrigir Campo*\n\n"
        f"Campo: `{field_name}`\n"
        f"Valor atual: `{current_value}`\n\n"
        f"Escolha uma opção:",
        parse_mode="Markdown",
        reply_markup=kb_field_correction(confirmation_id, field_name, str(current_value))
    )
    
    await callback.answer()


@router.callback_query(F.data.startswith("learning_progress:"))
async def cb_learning_progress(callback: CallbackQuery) -> None:
    """Mostra progresso do aprendizado."""
    if callback.from_user.id != settings.MASTER_TELEGRAM_ID:
        await callback.answer("⛔ Apenas o gestor pode ver estatísticas.", show_alert=True)
        return
    
    if not _confirmation:
        await callback.answer("❌ Serviço de confirmação indisponível.", show_alert=True)
        return
    
    try:
        progress = await _confirmation.get_learning_progress()
        
        lines = [
            "📊 *Progresso do Aprendizado*\n",
            f"📋 Total de regras: {progress['total_rules']}",
            f"🤖 Processamento automático: {progress['auto_process_percentage']:.1f}%",
            f"🔍 Confirmação seletiva: {progress['selective_percentage']:.1f}%",
            "",
            "*Por Campo:*"
        ]
        
        for field, rules in progress["rules_by_field"].items():
            avg_accuracy = sum(r["accuracy"] for r in rules) / len(rules) if rules else 0
            lines.append(f"• {field}: {avg_accuracy:.1%} precisão")
        
        await callback.message.edit_text(
            "\n".join(lines),
            parse_mode="Markdown",
            reply_markup=kb_learning_stats()
        )
    except Exception as e:
        logger.error(f"[Confirmation] Erro ao obter progresso: {e}")
        await callback.answer("❌ Erro ao carregar estatísticas.", show_alert=True)
    
    await callback.answer()


@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    """Comando para visualizar estatísticas de aprendizado."""
    if message.from_user.id != settings.MASTER_TELEGRAM_ID:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return
    
    if not _confirmation:
        await message.answer("❌ Serviço de confirmação não disponível.")
        return
    
    try:
        progress = await _confirmation.get_learning_progress()
        pending = await _confirmation.get_pending_confirmations()
        
        lines = [
            "📊 *Estatísticas do Sistema*\n",
            f"⏳ Confirmações pendentes: {len(pending)}",
            f"📋 Regras de aprendizado: {progress['total_rules']}",
            f"🤖 Automático: {progress['auto_process_percentage']:.1f}%",
            f"🔍 Seletivo: {progress['selective_percentage']:.1f}%",
            "",
            "*Progresso por Frentista:*"
        ]
        
        for frentista_id, rules in progress["rules_by_frentista"].items():
            auto_rules = len([r for r in rules if r["level"] == "auto_process"])
            total_rules = len(rules)
            auto_percent = (auto_rules / total_rules * 100) if total_rules > 0 else 0
            lines.append(f"• Frentista {frentista_id}: {auto_percent:.0f}% automático")
        
        await message.answer("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"[Confirmation] Erro ao obter estatísticas: {e}")
        await message.answer("❌ Erro ao carregar estatísticas.")


@router.message(Command("confirmacoes"))
async def cmd_confirmacoes(message: Message) -> None:
    """Lista confirmações pendentes."""
    if message.from_user.id != settings.MASTER_TELEGRAM_ID:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return
    
    if not _confirmation:
        await message.answer("❌ Serviço de confirmação não disponível.")
        return
    
    try:
        pending = await _confirmation.get_pending_confirmations()
        
        if not pending:
            await message.answer("✅ Nenhuma confirmação pendente.")
            return
        
        lines = [f"⏳ *{len(pending)} Confirmação(ões) Pendente(s)*\n"]
        
        for conf in pending[:10]:  # Máximo 10
            age = datetime.now() - conf.created_at
            lines.append(
                f"• `{conf.id[:8]}...` - {conf.frentista_name}\n"
                f"  📅 {age.seconds//60}min atrás"
            )
        
        if len(pending) > 10:
            lines.append(f"\n... e mais {len(pending)-10} confirmações")
        
        await message.answer("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"[Confirmation] Erro ao listar confirmações: {e}")
        await message.answer("❌ Erro ao carregar confirmações.")


@router.message(Command("ignorar_auditoria"))
async def cmd_ignorar_auditoria(message: Message) -> None:
    """
    Master ignora/descarta um item de auditoria.
    Uso: /ignorar_auditoria <id> <motivo>
    """
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=2)
    if len(partes) < 3:
        await message.answer("Uso: /ignorar_auditoria <id> <motivo>")
        return

    item_id  = partes[1].strip()
    motivo   = partes[2].strip()
    item = contingency_service.resolver_auditoria(item_id, {"acao": "ignorado", "motivo": motivo})

    if not item:
        await message.answer(f"❌ Auditoria `{item_id}` não encontrada.", parse_mode="Markdown")
        return

    await message.answer(f"🗑️ Auditoria `{item_id}` descartada: _{motivo}_", parse_mode="Markdown")


@router.message(Command("pendencias"))
async def cmd_pendencias(message: Message) -> None:
    """Master consulta pendências de uma sessão. Uso: /pendencias <session_id>"""
    if message.from_user.id != master_mode_service.master_id:
        await message.answer("⛔ Comando exclusivo do gestor.")
        return

    partes = message.text.split(maxsplit=1)
    if len(partes) < 2:
        await message.answer("Uso: /pendencias <session_id>")
        return

    session_id = partes[1].strip()
    company_id = _get_company_id(message.from_user.id)
    resumo = contingency_service.resumo_pendencias(session_id, company_id)

    linhas = [
        f"📋 *Pendências da sessão `{session_id}`*",
        f"📝 Post-its pendentes: {resumo['postits_pendentes']}",
        f"🚩 Auditorias pendentes: {resumo['auditorias_pendentes']}",
        f"{'✅ Pode exportar' if resumo['pode_exportar'] else '⚠️ Resolva pendências antes de exportar'}",
    ]
    if resumo["postits"]:
        linhas.append("\n*Post-its:*")
        for p in resumo["postits"]:
            linhas.append(
                f"  • `{p['id']}` | campo: {p['campo']} | {p['motivo']}",
            )

    await message.answer("\n".join(linhas), parse_mode="Markdown")
