# services/user_service.py
"""
UserService — CRUD de usuários + Middleware de autenticação multi-tenant.

Fluxo de auth por telegram_id:
  1. Busca user por telegram_id no banco.
  2. Verifica status == ATIVO.
  3. Retorna (user, company) — company_id é usado em toda query subsequente.
  4. Se não encontrado ou INATIVO → lança AuthError.

O middleware `require_active_user` é chamado antes de qualquer processamento de imagem.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from core.database import db
from core.logging import get_logger
from models.user import User, Company, UserAction, UserStatus, UserRole, ActionType

logger = get_logger(__name__)

TABLE_USERS    = "users"
TABLE_COMPANIES = "companies"
TABLE_ACTIONS  = "user_actions"


# ─── Exceções ─────────────────────────────────────────────────────────────────

class AuthError(Exception):
    """Lançada quando o usuário não pode processar imagens."""
    def __init__(self, motivo: str, telegram_id: Optional[int] = None):
        self.motivo = motivo
        self.telegram_id = telegram_id
        super().__init__(motivo)


class UserNotFoundError(AuthError):
    pass


class UserInactiveError(AuthError):
    pass


class CompanyNotFoundError(AuthError):
    pass


# ─── Contexto de Autenticação ─────────────────────────────────────────────────

@dataclass
class AuthContext:
    """
    Contexto de autenticação retornado pelo middleware.
    Disponível durante todo o processamento de uma mensagem.
    """
    user: User
    company: Company

    @property
    def company_id(self) -> str:
        return self.company.id

    @property
    def telegram_id(self) -> int:
        return self.user.telegram_id

    @property
    def threshold_atual(self) -> float:
        return self.user.threshold_atual

    @property
    def pode_processar(self) -> bool:
        return self.user.pode_processar()


# ─── UserService ──────────────────────────────────────────────────────────────

class UserService:

    def __init__(self) -> None:
        logger.info("UserService inicializado.")

    # ── Middleware de Autenticação ────────────────────────────────────────────

    async def require_active_user(self, telegram_id: int) -> AuthContext:
        """
        Middleware principal. Deve ser chamado antes de qualquer processamento.

        Raises:
            UserNotFoundError   — telegram_id não cadastrado.
            UserInactiveError   — usuário existe mas está INATIVO/BLOQUEADO.
            CompanyNotFoundError — empresa do usuário não encontrada.
        """
        # 1. Busca usuário
        user = await self.buscar_por_telegram_id(telegram_id)
        if user is None:
            logger.warning("[Auth] telegram_id=%d não encontrado.", telegram_id)
            await self._log_acesso_negado(telegram_id, "Usuário não cadastrado")
            raise UserNotFoundError(
                "Você não está cadastrado no Logos Eye. "
                "Fale com o seu gestor para solicitar acesso.",
                telegram_id=telegram_id,
            )

        # 2. Verifica status
        if not user.ativo:
            logger.warning("[Auth] telegram_id=%d status=%s.", telegram_id, user.status)
            await self._log_acesso_negado(telegram_id, f"Usuário {user.status.value}")
            raise UserInactiveError(
                f"Sua conta está {user.status.value}. "
                "Entre em contato com o gestor.",
                telegram_id=telegram_id,
            )

        # 3. Busca empresa
        company = await self.buscar_empresa(user.company_id)
        if company is None:
            raise CompanyNotFoundError(
                "Empresa não encontrada. Contate o suporte.",
                telegram_id=telegram_id,
            )

        # 4. Atualiza último acesso
        await self._atualizar_ultimo_acesso(user)

        logger.info(
            "[Auth] OK: telegram_id=%d | user=%s | company=%s",
            telegram_id, user.nome_completo or "?", company.nome,
        )
        return AuthContext(user=user, company=company)

    # ── CRUD Usuário ─────────────────────────────────────────────────────────

    async def buscar_por_telegram_id(self, telegram_id: int) -> Optional[User]:
        """Busca um usuário pelo telegram_id. Retorna None se não encontrado."""
        res = (
            db.table(TABLE_USERS)
            .select("*")
            .eq("telegram_id", telegram_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return User(**res.data[0])

    async def buscar_por_id(self, user_id: str) -> Optional[User]:
        res = db.table(TABLE_USERS).select("*").eq("id", user_id).limit(1).execute()
        if not res.data:
            return None
        return User(**res.data[0])

    async def criar_usuario(
        self,
        telegram_id: int,
        company_id: str,
        nome: Optional[str] = None,
        role: UserRole = UserRole.FRENTISTA,
    ) -> User:
        """Cria um novo usuário. Status inicial: PENDENTE_APROVACAO."""
        from models.user import UserStatus
        user = User(
            telegram_id=telegram_id,
            company_id=company_id,
            nome_completo=nome,
            role=role,
            status=UserStatus.PENDENTE_APROVACAO,
        )
        db.table(TABLE_USERS).insert(user.model_dump()).execute()
        logger.info("[UserService] Usuário criado: telegram_id=%d", telegram_id)
        return user

    async def ativar_usuario(self, telegram_id: int) -> Optional[User]:
        db.table(TABLE_USERS).update(
            {"status": UserStatus.ATIVO.value}
        ).eq("telegram_id", telegram_id).execute()
        return await self.buscar_por_telegram_id(telegram_id)

    async def bloquear_usuario(self, telegram_id: int) -> None:
        db.table(TABLE_USERS).update(
            {"status": UserStatus.BLOQUEADO.value}
        ).eq("telegram_id", telegram_id).execute()
        logger.warning("[UserService] Usuário bloqueado: telegram_id=%d", telegram_id)

    async def atualizar_threshold(self, user_id: str, novo_threshold: float) -> None:
        """Atualiza o threshold de confiança do usuário (chamado pelo UncertaintyService)."""
        db.table(TABLE_USERS).update(
            {"threshold_atual": round(novo_threshold, 4)}
        ).eq("id", user_id).execute()
        logger.info(
            "[UserService] Threshold atualizado: user_id=%s → %.2f",
            user_id, novo_threshold,
        )

    async def incrementar_metricas(
        self,
        user_id: str,
        confirmacoes: int = 0,
        correcoes: int = 0,
        fechamentos: int = 0,
    ) -> None:
        """Incrementa contadores de aprendizado do usuário."""
        user = await self.buscar_por_id(user_id)
        if not user:
            return
        user.total_confirmacoes += confirmacoes
        user.total_correcoes    += correcoes
        user.total_fechamentos  += fechamentos
        user.atualizar_taxa_acerto()

        db.table(TABLE_USERS).update({
            "total_confirmacoes": user.total_confirmacoes,
            "total_correcoes":    user.total_correcoes,
            "total_fechamentos":  user.total_fechamentos,
            "taxa_acerto":        user.taxa_acerto,
        }).eq("id", user_id).execute()

    # ── CRUD Empresa ─────────────────────────────────────────────────────────

    async def buscar_empresa(self, company_id: str) -> Optional[Company]:
        res = (
            db.table(TABLE_COMPANIES)
            .select("*")
            .eq("id", company_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return Company(**res.data[0])

    async def listar_usuarios_empresa(self, company_id: str) -> list[User]:
        res = (
            db.table(TABLE_USERS)
            .select("*")
            .eq("company_id", company_id)
            .execute()
        )
        return [User(**r) for r in (res.data or [])]

    # ── Log de Ações ─────────────────────────────────────────────────────────

    async def registrar_acao(self, action: UserAction) -> None:
        """Persiste uma UserAction no banco (log de auditoria de ações)."""
        db.table(TABLE_ACTIONS).insert(action.model_dump()).execute()

    async def historico_usuario(
        self,
        telegram_id: int,
        limit: int = 50,
    ) -> list[UserAction]:
        res = (
            db.table(TABLE_ACTIONS)
            .select("*")
            .eq("telegram_id", telegram_id)
            .order("timestamp", desc=True)
            .limit(limit)
            .execute()
        )
        return [UserAction(**r) for r in (res.data or [])]

    # ── Internos ─────────────────────────────────────────────────────────────

    async def _atualizar_ultimo_acesso(self, user: User) -> None:
        db.table(TABLE_USERS).update(
            {"ultimo_acesso": datetime.utcnow().isoformat()}
        ).eq("id", user.id).execute()

    async def _log_acesso_negado(self, telegram_id: int, motivo: str) -> None:
        db.table(TABLE_ACTIONS).insert({
            "company_id": "SISTEMA",
            "user_id": "SISTEMA",
            "telegram_id": telegram_id,
            "tipo": ActionType.ACESSO_NEGADO.value,
            "descricao": motivo,
            "timestamp": datetime.utcnow().isoformat(),
        }).execute()
