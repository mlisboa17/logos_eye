# services/telegram/keyboards.py
"""
Teclados inline do Telegram para confirmação rápida.
Frentista não digita: só toca em botões.
"""
from __future__ import annotations
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from models.accounts import BandeiraCartao, ModalidadeCartao


def kb_confirmar_transacao(transaction_id: str) -> InlineKeyboardMarkup:
    """Botões para confirmar ou corrigir uma transação."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ Confirmar",
            callback_data=f"confirm:{transaction_id}",
        ),
        InlineKeyboardButton(
            text="✏️ Corrigir",
            callback_data=f"edit:{transaction_id}",
        ),
        InlineKeyboardButton(
            text="❌ Cancelar",
            callback_data=f"reject:{transaction_id}",
        ),
    )
    return builder.as_markup()


def kb_bandeira(question_id: str) -> InlineKeyboardMarkup:
    """Seleção de bandeira de cartão."""
    builder = InlineKeyboardBuilder()
    bandeiras = [
        BandeiraCartao.VISA,
        BandeiraCartao.MASTERCARD,
        BandeiraCartao.ELO,
        BandeiraCartao.AMEX,
        BandeiraCartao.HIPERCARD,
        BandeiraCartao.PIX,
    ]
    for b in bandeiras:
        builder.add(
            InlineKeyboardButton(
                text=b.value,
                callback_data=f"answer:{question_id}:{b.value}",
            )
        )
    builder.adjust(3)
    return builder.as_markup()


def kb_modalidade(question_id: str) -> InlineKeyboardMarkup:
    """Seleção de modalidade."""
    builder = InlineKeyboardBuilder()
    opcoes = [
        ("💳 Débito", ModalidadeCartao.DEBITO.value),
        ("💳 Crédito 1x", ModalidadeCartao.CREDITO_1X.value),
        ("💳 Crédito Parc.", ModalidadeCartao.CREDITO_PARCELADO.value),
        ("📲 PIX", ModalidadeCartao.PIX.value),
    ]
    for label, val in opcoes:
        builder.add(
            InlineKeyboardButton(
                text=label,
                callback_data=f"answer:{question_id}:{val}",
            )
        )
    builder.adjust(2)
    return builder.as_markup()


def kb_sim_nao(callback_prefix: str, extra: str = "") -> InlineKeyboardMarkup:
    """Teclado genérico Sim/Não."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ Sim",
            callback_data=f"{callback_prefix}:sim:{extra}",
        ),
        InlineKeyboardButton(
            text="❌ Não",
            callback_data=f"{callback_prefix}:nao:{extra}",
        ),
    )
    return builder.as_markup()


def kb_master_confirmation(confirmation_id: str) -> InlineKeyboardMarkup:
    """Teclado para confirmação do usuário master."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ Confirmar Tudo",
            callback_data=f"master_confirm:{confirmation_id}",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="❌ Rejeitar Tudo", 
            callback_data=f"master_reject:{confirmation_id}",
        ),
        InlineKeyboardButton(
            text="✏️ Corrigir Campos",
            callback_data=f"master_correct:{confirmation_id}",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="📊 Ver Progresso",
            callback_data=f"learning_progress:{confirmation_id}",
        )
    )
    return builder.as_markup()


def kb_field_correction(confirmation_id: str, field_name: str, current_value: str) -> InlineKeyboardMarkup:
    """Teclado para correção de um campo específico."""
    builder = InlineKeyboardBuilder()
    
    # Sugestões automáticas baseadas no tipo de campo
    suggestions = _get_field_suggestions(field_name, current_value)
    
    for suggestion in suggestions[:3]:  # Máximo 3 sugestões
        builder.add(
            InlineKeyboardButton(
                text=f"💡 {suggestion}",
                callback_data=f"field_suggest:{confirmation_id}:{field_name}:{suggestion}",
            )
        )
    
    builder.row(
        InlineKeyboardButton(
            text="✏️ Digitar Novo Valor",
            callback_data=f"field_manual:{confirmation_id}:{field_name}",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="✅ Manter Original",
            callback_data=f"field_keep:{confirmation_id}:{field_name}",
        ),
        InlineKeyboardButton(
            text="◀️ Voltar",
            callback_data=f"master_correct:{confirmation_id}",
        )
    )
    
    return builder.as_markup()


def kb_correction_menu(confirmation_id: str, extracted_data: dict) -> InlineKeyboardMarkup:
    """Menu para selecionar qual campo corrigir."""
    builder = InlineKeyboardBuilder()
    
    # Agrupa campos por categoria
    categories = {
        "💳 Cartões": ["bandeira", "modalidade", "valor_brl", "autorizacao", "horario"],
        "👥 Funcionários": ["nome_funcionario", "caligrafia"],
        "💸 Despesas": ["tipo_despesa", "valor_despesa", "descricao_despesa"]
    }
    
    for category, fields in categories.items():
        category_fields = [f for f in fields if f in extracted_data]
        if category_fields:
            builder.row(
                InlineKeyboardButton(
                    text=category,
                    callback_data=f"category_dummy",  # Apenas visual
                )
            )
            for field in category_fields:
                builder.row(
                    InlineKeyboardButton(
                        text=f"✏️ {field}: {str(extracted_data[field])[:20]}...",
                        callback_data=f"correct_field:{confirmation_id}:{field}",
                    )
                )
    
    builder.row(
        InlineKeyboardButton(
            text="✅ Finalizar Correções",
            callback_data=f"master_confirm:{confirmation_id}",
        ),
        InlineKeyboardButton(
            text="❌ Cancelar",
            callback_data=f"master_reject:{confirmation_id}",
        )
    )
    
    return builder.as_markup()


def kb_learning_stats() -> InlineKeyboardMarkup:
    """Teclado para visualizar estatísticas de aprendizado."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📈 Progresso Geral",
            callback_data="stats_general",
        ),
        InlineKeyboardButton(
            text="👥 Por Frentista", 
            callback_data="stats_frentista",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="📋 Por Campo",
            callback_data="stats_field",
        ),
        InlineKeyboardButton(
            text="📅 Histórico",
            callback_data="stats_history",
        )
    )
    return builder.as_markup()


def _get_field_suggestions(field_name: str, current_value: str) -> list[str]:
    """Gera sugestões inteligentes para correção de campos."""
    suggestions = []
    
    if field_name == "bandeira":
        # Sugestões de bandeiras mais comuns
        common_bandeiras = ["VISA", "MASTERCARD", "ELO", "PIX"]
        suggestions = [b for b in common_bandeiras if b.lower() != current_value.lower()][:3]
    
    elif field_name == "modalidade":
        # Sugestões de modalidades
        suggestions = ["DÉBITO", "CRÉDITO 1X", "CRÉDITO PARCELADO", "PIX"]
        suggestions = [m for m in suggestions if m.lower() != current_value.lower()][:3]
    
    elif field_name in ["valor_brl", "valor_despesa"]:
        # Sugestões para valores (formatação comum)
        try:
            value = float(current_value.replace(",", "."))
            suggestions = [
                f"{value:.2f}".replace(".", ","),
                f"{value*10:.2f}".replace(".", ","),  # Se esqueceu da vírgula
                f"{value/10:.2f}".replace(".", ","),   # Se colocou vírgula errada
            ]
        except:
            suggestions = ["0,00", "10,00", "50,00"]
    
    elif field_name == "horario":
        # Sugestões de horários comuns
        import datetime
        now = datetime.datetime.now()
        suggestions = [
            now.strftime("%H:%M"),
            (now - datetime.timedelta(hours=1)).strftime("%H:%M"),
            (now - datetime.timedelta(hours=2)).strftime("%H:%M"),
        ]
    
    return suggestions[:3]  # Máximo 3 sugestões


def kb_exportar_sessao(session_id: str) -> InlineKeyboardMarkup:
    """Botão final de exportação para o ERP."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🚀 Exportar para ERP",
            callback_data=f"export:{session_id}",
        ),
        InlineKeyboardButton(
            text="👁 Revisar tudo",
            callback_data=f"review:{session_id}",
        ),
    )
    return builder.as_markup()


def kb_opcoes_livres(question_id: str, opcoes: list[str]) -> InlineKeyboardMarkup:
    """Gera teclado com lista de opções dinâmicas."""
    builder = InlineKeyboardBuilder()
    for op in opcoes:
        builder.add(
            InlineKeyboardButton(
                text=op,
                callback_data=f"answer:{question_id}:{op}",
            )
        )
    builder.add(
        InlineKeyboardButton(
            text="✍️ Digitar manualmente",
            callback_data=f"manual:{question_id}",
        )
    )
    builder.adjust(2)
    return builder.as_markup()


# ─── Teclados de Contingência ─────────────────────────────────────────────────

def kb_contingencia(transaction_id: str, session_id: str) -> InlineKeyboardMarkup:
    """
    Teclado completo de contingência — aparece quando o sistema não resolveu.
    Combina: escalonamento Master + Post-it + solicitação de close-up.
    """
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🚩 Enviar para Auditoria Master",
            callback_data=f"audit:{transaction_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="📝 Salvar como Não Identificado",
            callback_data=f"postit:{transaction_id}",
        ),
        InlineKeyboardButton(
            text="📸 Enviar Foto de Close",
            callback_data=f"closeup:{transaction_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🔊 Explicar por Áudio",
            callback_data=f"explain_audio:{session_id}",
        ),
    )
    return builder.as_markup()


def kb_divergencia(session_id: str) -> InlineKeyboardMarkup:
    """
    Teclado para quando há AlertaCrítico de divergência.
    Frentista pode justificar, escalar ou pedir explicação em áudio.
    """
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✍️ Justificar divergência",
            callback_data=f"justify:{session_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🔊 Explicar por Áudio",
            callback_data=f"explain_audio:{session_id}",
        ),
        InlineKeyboardButton(
            text="🚩 Escalar para Master",
            callback_data=f"audit_session:{session_id}",
        ),
    )
    return builder.as_markup()


def kb_sugestao_preditiva(
    session_id: str,
    transaction_id: str,
    nome_sugerido: str,
    conta_sugerida: str,
) -> InlineKeyboardMarkup:
    """
    Teclado com sugestão preditiva do colaborador.
    Aparece quando o sistema identifica padrão no histórico.
    """
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=f"✅ Sim, é {nome_sugerido}",
            callback_data=f"pred_confirm:{transaction_id}:{conta_sugerida}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="❌ Não, é outro",
            callback_data=f"pred_reject:{transaction_id}",
        ),
        InlineKeyboardButton(
            text="✍️ Digitar nome",
            callback_data=f"manual_name:{transaction_id}",
        ),
    )
    return builder.as_markup()


def kb_closeup_recebido(transaction_id: str) -> InlineKeyboardMarkup:
    """Teclado após receber a foto de close — confirma ou reescalona."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ Confirmar leitura",
            callback_data=f"confirm:{transaction_id}",
        ),
        InlineKeyboardButton(
            text="🚩 Ainda ilegível → Master",
            callback_data=f"audit:{transaction_id}",
        ),
    )
    return builder.as_markup()


def kb_postit_resolvido(postit_id: str) -> InlineKeyboardMarkup:
    """Botões para o Master resolver um post-it digital."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✏️ Informar valor correto",
            callback_data=f"resolve_postit:{postit_id}",
        ),
        InlineKeyboardButton(
            text="🗑️ Ignorar este item",
            callback_data=f"dismiss_postit:{postit_id}",
        ),
    )
    return builder.as_markup()
