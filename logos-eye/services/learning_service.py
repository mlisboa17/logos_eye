# services/learning_service.py
"""
LearningService — Memória de caligrafia e decisões.
v2 — Integrado com UncertaintyService.

Responsabilidades:
  - Salvar patches de caligrafia no Supabase Storage
  - Persistir DecisionMemory no banco
  - Atualizar FrentistaProfile + threshold do User
  - Confirmar leitura (aprendizado positivo)
  - Registrar erro + ErroMemoria (aprendizado negativo)
  - Exportar patches para re-treino futuro (formato JSONL)
"""
from __future__ import annotations
import io
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

import numpy as np

from core.config import settings
from core.database import get_db
from core.logging import get_logger
from models.learning import HandwritingPatch, DecisionMemory, FrentistaProfile
from models.user import User, UserAction, ActionType
from models.audit import AuditLog, AuditAction

logger = get_logger(__name__)

TABLE_ERRO_MEMORIA = "erro_memorias"


class LearningService:

    TABLE_PATCHES = "handwriting_patches"
    TABLE_DECISIONS = "decision_memories"
    TABLE_PROFILES = "frentista_profiles"

    def __init__(self) -> None:
        logger.info("LearningService inicializado.")

    # ── Patches de Caligrafia ─────────────────────────────────────────────────

    async def salvar_patch(
        self,
        frentista_id: int,
        campo: str,
        texto_correto: str,
        imagem_recorte: Union[bytes, np.ndarray],
        imagem_sessao_path: str,
        bbox: Optional[list[int]] = None,
        texto_ocr: Optional[str] = None,
        confianca_ocr: float = 0.0,
    ) -> HandwritingPatch:
        """
        Salva um fragmento de caligrafia no Storage e registra no banco.
        """
        # Converte imagem para bytes se necessário
        if isinstance(imagem_recorte, np.ndarray):
            imagem_recorte = self._ndarray_to_bytes(imagem_recorte)

        # Upload para Supabase Storage
        patch_filename = f"{frentista_id}/{campo}/{uuid.uuid4()}.jpg"
        storage_path = await self._upload_storage(
            bucket=settings.SUPABASE_BUCKET_HANDWRITING,
            filename=patch_filename,
            data=imagem_recorte,
        )

        patch = HandwritingPatch(
            frentista_telegram_id=frentista_id,
            campo=campo,
            texto_correto=texto_correto,
            texto_ocr_original=texto_ocr,
            imagem_recorte_path=storage_path,
            imagem_sessao_path=imagem_sessao_path,
            bbox=bbox,
            confianca_ocr=confianca_ocr,
            foi_correcao=texto_ocr is not None and texto_ocr != texto_correto,
        )

        # Persiste no banco
        get_db().table(self.TABLE_PATCHES).insert(patch.model_dump()).execute()

        # Log de auditoria
        await self._audit(
            AuditAction.PATCH_SALVO,
            f"Patch salvo: frentista={frentista_id}, campo={campo}, texto='{texto_correto}'",
            frentista_id=frentista_id,
        )

        # Atualiza perfil
        await self._atualizar_perfil(frentista_id, patch_id=patch.id)

        logger.info(
            "[Learning] Patch salvo: frentista=%d, campo=%s, storage=%s",
            frentista_id, campo, storage_path,
        )
        return patch

    # ── Memória de Decisões ───────────────────────────────────────────────────

    async def salvar_decisao(
        self,
        texto_detectado: str,
        codigo_sugerido: str,
        codigo_correto: str,
        campo: str,
        frentista_id: Optional[int] = None,
        contexto: Optional[dict] = None,
    ) -> DecisionMemory:
        """
        Persiste uma correção de classificação para aprendizado futuro.
        """
        decisao = DecisionMemory(
            frentista_telegram_id=frentista_id,
            texto_detectado=texto_detectado,
            codigo_sugerido=codigo_sugerido,
            codigo_correto=codigo_correto,
            campo=campo,
            contexto=contexto or {},
        )

        get_db().table(self.TABLE_DECISIONS).insert(decisao.model_dump()).execute()

        await self._audit(
            AuditAction.DECISAO_APRENDIDA,
            f"Decisão: '{texto_detectado}' {codigo_sugerido} → {codigo_correto}",
            frentista_id=frentista_id,
            valor_anterior=codigo_sugerido,
            valor_novo=codigo_correto,
        )

        await self._atualizar_perfil(frentista_id, decision_id=decisao.id, foi_correcao=True)

        logger.info(
            "[Learning] Decisão salva: '%s' %s → %s",
            texto_detectado, codigo_sugerido, codigo_correto,
        )
        return decisao

    # ── Carregamento para Startup ─────────────────────────────────────────────

    async def carregar_decisoes(self) -> list[DecisionMemory]:
        """Carrega todas as DecisionMemory do banco para o ClassifierService."""
        res = get_db().table(self.TABLE_DECISIONS).select("*").execute()
        decisoes = [DecisionMemory(**r) for r in (res.data or [])]
        logger.info("[Learning] %d decisões carregadas.", len(decisoes))
        return decisoes

    async def carregar_patches_frentista(
        self, frentista_id: int
    ) -> list[HandwritingPatch]:
        """Carrega patches de um frentista específico."""
        res = (
            get_db().table(self.TABLE_PATCHES)
            .select("*")
            .eq("frentista_telegram_id", frentista_id)
            .execute()
        )
        return [HandwritingPatch(**r) for r in (res.data or [])]

    # ── Perfil do Frentista ───────────────────────────────────────────────────

    async def _atualizar_perfil(
        self,
        frentista_id: Optional[int],
        patch_id: Optional[str] = None,
        decision_id: Optional[str] = None,
        foi_correcao: bool = False,
    ) -> None:
        if frentista_id is None:
            return

        # Busca ou cria perfil
        res = (
            get_db().table(self.TABLE_PROFILES)
            .select("*")
            .eq("telegram_id", frentista_id)
            .execute()
        )

        if res.data:
            perfil = FrentistaProfile(**res.data[0])
        else:
            perfil = FrentistaProfile(telegram_id=frentista_id)

        if patch_id:
            perfil.patches_ids.append(patch_id)
        if decision_id:
            perfil.decisions_ids.append(decision_id)
        if foi_correcao:
            perfil.total_correcoes += 1

        perfil.total_fechamentos += 1
        perfil.atualizar_taxa_acerto()

        get_db().table(self.TABLE_PROFILES).upsert(
            perfil.model_dump(), on_conflict="telegram_id"
        ).execute()

    # ── Exportação para Re-treino ─────────────────────────────────────────────

    async def exportar_dataset_treino(
        self, output_path: Path
    ) -> int:
        """
        Exporta todos os patches em formato JSONL para re-treino futuro.
        Retorna número de registros exportados.
        """
        res = db.table(self.TABLE_PATCHES).select("*").execute()
        patches = res.data or []

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for p in patches:
                f.write(json.dumps(p, ensure_ascii=False, default=str) + "\n")

        logger.info("[Learning] Dataset exportado: %d patches → %s", len(patches), output_path)
        return len(patches)

    # ── Confirmação de Leitura (Aprendizado Positivo) ─────────────────────────

    async def confirmar_leitura(
        self,
        user: User,
        session_id: str,
        campo: str,
        valor_confirmado: str,
        confianca_ocr: float,
        imagem_recorte: Optional[Union[bytes, np.ndarray]] = None,
        imagem_sessao_path: str = "",
        bbox: Optional[list[int]] = None,
    ) -> None:
        """
        Registra que o usuário confirmou a leitura do OCR.
        Salva patch de caligrafia (se imagem fornecida) e incrementa métricas.
        Chama UncertaintyService para verificar redução de threshold.
        """
        from services.uncertainty_service import UncertaintyService
        uncertainty = UncertaintyService()

        # 1. Salva patch se tiver imagem
        if imagem_recorte is not None and imagem_sessao_path:
            await self.salvar_patch(
                frentista_id=user.telegram_id,
                campo=campo,
                texto_correto=valor_confirmado,
                imagem_recorte=imagem_recorte,
                imagem_sessao_path=imagem_sessao_path,
                bbox=bbox,
                confianca_ocr=confianca_ocr,
            )

        # 2. Registra UserAction de confirmação
        action = UserAction.confirmacao(
            user=user,
            session_id=session_id,
            campo=campo,
            valor_ocr=valor_confirmado,
            confianca=confianca_ocr,
        )
        get_db().table("user_actions").insert(action.model_dump()).execute()

        # 3. Incrementa métricas no banco
        get_db().table("users").update({
            "total_confirmacoes": user.total_confirmacoes + 1,
        }).eq("id", user.id).execute()

        # 4. Verifica redução de threshold
        user.total_confirmacoes += 1
        resultado = uncertainty.confirmar_leitura(user, campo, valor_confirmado, confianca_ocr)

        if resultado.threshold_reduziu:
            get_db().table("users").update(
                {"threshold_atual": resultado.threshold_novo}
            ).eq("id", user.id).execute()
            logger.info(
                "[Learning] Threshold reduzido para telegram_id=%d: %.2f → %.2f",
                user.telegram_id, resultado.threshold_anterior, resultado.threshold_novo,
            )

        # 5. Audit
        await self._audit(
            AuditAction.PATCH_SALVO,
            f"Confirmação: campo={campo} valor='{valor_confirmado}' "
            f"conf={confianca_ocr:.2f} threshold={'reduzido' if resultado.threshold_reduziu else 'mantido'}",
            frentista_id=user.telegram_id,
        )

    # ── Registro de Correção (Aprendizado Negativo + Memória de Erro) ─────────

    async def registrar_correcao(
        self,
        user: User,
        session_id: str,
        campo: str,
        valor_ocr: str,
        valor_correto: str,
        codigo_sugerido: Optional[str] = None,
        codigo_correto: Optional[str] = None,
    ) -> None:
        """
        Registra que o usuário CORRIGIU a leitura do OCR.
        Salva DecisionMemory + ErroMemoria.
        NÃO reduz threshold (erro aumenta cautela).
        """
        from services.uncertainty_service import UncertaintyService
        uncertainty = UncertaintyService()

        # 1. ErroMemoria no UncertaintyService
        erro = uncertainty.registrar_correcao(
            user=user,
            campo=campo,
            valor_ocr=valor_ocr,
            valor_correto=valor_correto,
            codigo_sugerido=codigo_sugerido,
            codigo_correto=codigo_correto,
        )

        # 2. Persiste ErroMemoria no banco
        get_db().table(TABLE_ERRO_MEMORIA).upsert(
            {k: v for k, v in erro.__dict__.items() if not k.startswith("_")},
            on_conflict="id",
        ).execute()

        # 3. Salva DecisionMemory (para o AccountingService)
        if codigo_sugerido and codigo_correto:
            await self.salvar_decisao(
                texto_detectado=valor_ocr,
                codigo_sugerido=codigo_sugerido,
                codigo_correto=codigo_correto,
                campo=campo,
                frentista_id=user.telegram_id,
                contexto={"valor_correto": valor_correto},
            )

        # 4. Registra UserAction de correção
        action = UserAction.correcao(
            user=user,
            session_id=session_id,
            campo=campo,
            valor_ocr=valor_ocr,
            valor_correto=valor_correto,
            codigo_sugerido=codigo_sugerido,
            codigo_correto=codigo_correto,
        )
        get_db().table("user_actions").insert(action.model_dump()).execute()

        # 5. Incrementa correções no banco
        get_db().table("users").update({
            "total_correcoes": user.total_correcoes + 1,
        }).eq("id", user.id).execute()

        # 6. Audit
        await self._audit(
            AuditAction.DECISAO_APRENDIDA,
            f"Correção: campo={campo} '{valor_ocr}'→'{valor_correto}' "
            f"conta: {codigo_sugerido}→{codigo_correto}",
            frentista_id=user.telegram_id,
            valor_anterior=valor_ocr,
            valor_novo=valor_correto,
        )
        logger.info(
            "[Learning] Correção registrada: telegram_id=%d campo=%s '%s'→'%s'",
            user.telegram_id, campo, valor_ocr, valor_correto,
        )

    # ── Carregamento de ErroMemoria no Startup ────────────────────────────────

    async def carregar_erros_memoria(self) -> list:
        """Carrega todas as ErroMemoria do banco para o UncertaintyService."""
        from services.uncertainty_service import ErroMemoria
        res = db.table(TABLE_ERRO_MEMORIA).select("*").execute()
        erros = []
        for r in (res.data or []):
            try:
                erros.append(ErroMemoria(**r))
            except Exception as e:
                logger.warning("[Learning] ErroMemoria inválida: %s", e)
        logger.info("[Learning] %d ErroMemoria carregadas.", len(erros))
        return erros

    # ── Utilitários ───────────────────────────────────────────────────────────

    async def _upload_storage(
        self, bucket: str, filename: str, data: bytes
    ) -> str:
        """Upload de arquivo para Supabase Storage. Retorna o path público."""
        db.storage.from_(bucket).upload(
            path=filename,
            file=data,
            file_options={"content-type": "image/jpeg"},
        )
        return f"{bucket}/{filename}"

    @staticmethod
    def _ndarray_to_bytes(img: np.ndarray) -> bytes:
        import cv2
        _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes()

    @staticmethod
    async def _audit(
        acao: AuditAction,
        descricao: str,
        frentista_id: Optional[int] = None,
        **kwargs,
    ) -> None:
        log = AuditLog.create(
            acao=acao,
            descricao=descricao,
            frentista_telegram_id=frentista_id,
            **kwargs,
        )
        get_db().table("audit_logs").insert(log.model_dump()).execute()
