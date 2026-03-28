# services/voice/intent_parser.py
"""
IntentParser — Extração de intenção e entidades do texto transcrito.

Reconhece:
  - Comandos operacionais ("confirmar", "corrigir", "mudar para", "lançar como")
  - Funcionários do cadastro (via EmployeeService — fuzzy matching, sem conta hardcoded)
  - Valores monetários ("50 reais", "R$ 150,00")
  - Dicas contextuais para o OCR ("essa nota é do Ítalo")

NEUTRO: A identificação da pessoa NÃO implica nenhuma classificação contábil.
A conta sugerida só é preenchida após aprendizado no Modo de Calibração.

Resultado é usado de duas formas:
  1. Execução direta de comando (IntentoComando)
  2. GoldHint para priorizar identificação do OCR (IntentoContexto)
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from models.employees import Funcionario


# ─── Tipos de Intenção ────────────────────────────────────────────────────────

class TipoIntencao(str, Enum):
    # Comandos diretos
    CONFIRMAR           = "confirmar"
    CORRIGIR_VALOR      = "corrigir_valor"
    MUDAR_BANDEIRA      = "mudar_bandeira"
    LANCAR_COMO_VALE    = "lancar_como_vale"
    EXPORTAR            = "exportar"
    CANCELAR            = "cancelar"
    # Contexto (dicas para OCR)
    CONTEXTO_PESSOA     = "contexto_pessoa"
    CONTEXTO_VALOR      = "contexto_valor"
    CONTEXTO_BANDEIRA   = "contexto_bandeira"
    # Sem intenção clara
    DESCONHECIDA        = "desconhecida"


# ─── Entidades extraídas ──────────────────────────────────────────────────────

@dataclass
class EntidadesVoz:
    pessoas: list[str] = field(default_factory=list)         # nomes detectados no texto
    funcionarios: list[object] = field(default_factory=list) # list[Funcionario] — neutro
    bandeiras: list[str] = field(default_factory=list)       # ["PREMMIA", "ELO DÉBITO"]
    valores_brl: list[float] = field(default_factory=list)   # [50.0, 150.0]
    conta_sugerida: Optional[str] = None                     # None até aprender
    codigo_gateway: Optional[str] = None                     # Ref do GatewaySelector
    refs_funcionario: list[str] = field(default_factory=list)# ["00023"] — IDs oficiais


# ─── Resultado completo ───────────────────────────────────────────────────────

@dataclass
class ResultadoIntencao:
    tipo: TipoIntencao
    entidades: EntidadesVoz
    texto_original: str
    confianca: float              # 0–1, baseada na precisão do match
    acao_imediata: bool           # True = execute agora; False = dica para OCR
    descricao: str                # texto legível para log

    def __str__(self) -> str:
        return (
            f"[{self.tipo.value}] conf={self.confianca:.0%} | "
            f"pessoas={self.entidades.pessoas} | "
            f"bandeiras={self.entidades.bandeiras} | "
            f"valores={self.entidades.valores_brl} | "
            f"conta={self.entidades.conta_sugerida}"
        )


# ─── Dicionários do ecossistema ───────────────────────────────────────────────
# PESSOAS: não há mais lista hardcoded aqui.
# A identificação usa EmployeeService (fuzzy matching sobre o cadastro real).
# IntentParser lazy-importa o employee_service para evitar dependência circular.

def _get_employee_service():
    try:
        from services.employee_service import employee_service
        return employee_service
    except Exception:
        return None

# Bandeira → (Ref oficial, variações de escrita)
_BANDEIRAS_REFS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"\bpremmi[ao]?\s*cr[eé]dito\b", re.I), "022", "PREMMIA CRÉDITO"),
    (re.compile(r"\bpremmi[ao]?\s*pix\b",          re.I), "023", "PREMMIA PIX"),
    (re.compile(r"\bpremmi[ao]?\s*d[eé]bito\b",    re.I), "027", "PREMMIA DÉBITO"),
    (re.compile(r"\bpremmi[ao]?\b",                re.I), "029", "PREMMIA"),
    (re.compile(r"\bpos\s*pagpix\b|\bpospix\b",    re.I), "014", "POS PAGPIX"),
    (re.compile(r"\bpix\b",                        re.I), "014", "PIX"),
    (re.compile(r"\bvisa\s*electron\b",            re.I), "031", "VISA ELECTRON"),
    (re.compile(r"\bhipercard\b",                  re.I), "032", "HIPERCARD"),
    (re.compile(r"\bmastercard\b|\bmaster\b",       re.I), "033", "MASTERCARD"),
    (re.compile(r"\bmaestro\b",                    re.I), "034", "MAESTRO"),
    (re.compile(r"\bvisa\b",                       re.I), "035", "VISA CRÉDITO"),
    (re.compile(r"\belo\s*d[eé]bito\b",            re.I), "036", "ELO DÉBITO"),
    (re.compile(r"\belo\b",                        re.I), "037", "ELO CRÉDITO"),
    (re.compile(r"\bamex\b|\bamerican\s*express\b",re.I), "008", "AMEX"),
    (re.compile(r"\bdiners\b",                     re.I), "009", "DINERS"),
]

# Padrões de valor monetário
_RE_VALOR = re.compile(
    r"r\$\s*([\d]+(?:[.,]\d{1,2})?)"               # "R$ 50" / "R$ 150,00"
    r"|(\d+(?:[.,]\d{1,2})?)\s*reais?"             # "50 reais" / "150,00 reais"
    r"|nota\s+de\s+([\d]+(?:[.,]\d{1,2})?)"        # "nota de 50" / "nota de 100"
    r"|\b(cinquenta|cem|duzentos|trezentos)\b",     # valores por extenso
    re.I,
)
_EXTENSO_PARA_FLOAT = {
    "cinquenta": 50.0, "cem": 100.0, "duzentos": 200.0, "trezentos": 300.0,
}
# Padrões de comando direto
_PADROES_COMANDO: list[tuple[re.Pattern, TipoIntencao]] = [
    (re.compile(r"\bconfirm[ae]r?\b|\bconfirma\b|\bconfirmado\b",         re.I), TipoIntencao.CONFIRMAR),
    (re.compile(r"\blan[cç]ar?\s+como\s+vale\b|\bcomo\s+vale\b",          re.I), TipoIntencao.LANCAR_COMO_VALE),
    (re.compile(r"\bmudar?\s+para\b|\btroca[r]?\s+para\b",                re.I), TipoIntencao.MUDAR_BANDEIRA),
    (re.compile(r"\bcorrig[ie]r?\s+valor\b|\bvalor\s+errado\b",           re.I), TipoIntencao.CORRIGIR_VALOR),
    (re.compile(r"\bexportar?\b|\benviar?\s+erp\b|\bmand[ae]r?\s+erp\b", re.I), TipoIntencao.EXPORTAR),
    (re.compile(r"\bcancelar?\b|\bdesistir?\b",                           re.I), TipoIntencao.CANCELAR),
]


# ─── IntentParser ─────────────────────────────────────────────────────────────

class IntentParser:
    """
    Extrai intenção + entidades de um texto transcrito pelo Whisper.

    Uso:
        parser = IntentParser()
        resultado = parser.parse("essa nota de 50 é do Sr. Moises")
        # resultado.tipo == TipoIntencao.CONTEXTO_PESSOA
        # resultado.entidades.conta_sugerida == "2.02.02"
        # resultado.entidades.valores_brl == [50.0]
    """

    def parse(self, texto: str) -> ResultadoIntencao:
        """Ponto de entrada principal."""
        entidades = self._extrair_entidades(texto)

        # 1. Tenta casar comando direto primeiro
        for pattern, tipo in _PADROES_COMANDO:
            if pattern.search(texto):
                # Para MUDAR_BANDEIRA, precisa ter bandeira nas entidades
                if tipo == TipoIntencao.MUDAR_BANDEIRA and not entidades.bandeiras:
                    continue
                return ResultadoIntencao(
                    tipo=tipo,
                    entidades=entidades,
                    texto_original=texto,
                    confianca=0.90,
                    acao_imediata=True,
                    descricao=self._descrever(tipo, entidades),
                )

        # 2. Contexto de pessoa (dica de ouro)
        if entidades.pessoas:
            tipo = TipoIntencao.CONTEXTO_PESSOA
            return ResultadoIntencao(
                tipo=tipo,
                entidades=entidades,
                texto_original=texto,
                confianca=0.85,
                acao_imediata=False,
                descricao=self._descrever(tipo, entidades),
            )

        # 3. Contexto de bandeira/gateway
        if entidades.bandeiras:
            tipo = TipoIntencao.CONTEXTO_BANDEIRA
            return ResultadoIntencao(
                tipo=tipo,
                entidades=entidades,
                texto_original=texto,
                confianca=0.80,
                acao_imediata=False,
                descricao=self._descrever(tipo, entidades),
            )

        # 4. Só tem valor — contexto genérico
        if entidades.valores_brl:
            return ResultadoIntencao(
                tipo=TipoIntencao.CONTEXTO_VALOR,
                entidades=entidades,
                texto_original=texto,
                confianca=0.60,
                acao_imediata=False,
                descricao=f"Valor mencionado: R$ {entidades.valores_brl[0]:.2f}",
            )

        # 5. Sem nada reconhecido
        return ResultadoIntencao(
            tipo=TipoIntencao.DESCONHECIDA,
            entidades=entidades,
            texto_original=texto,
            confianca=0.10,
            acao_imediata=False,
            descricao="Nenhuma intenção reconhecida.",
        )

    # ── Extração de entidades ─────────────────────────────────────────────────

    def _extrair_entidades(self, texto: str) -> EntidadesVoz:
        pessoas: list[str] = []
        funcionarios: list[object] = []
        refs_funcionario: list[str] = []
        bandeiras: list[str] = []
        codigo_gateway: Optional[str] = None

        # Pessoas: usa EmployeeService (fuzzy matching sobre cadastro real)
        # Sem conta hardcoded — o sistema aprende durante o MODO_CALIBRACAO
        svc = _get_employee_service()
        if svc:
            resultados = svc.extrair_de_texto(texto)
            for r in resultados:
                if r.identificado and r.funcionario:
                    nome_display = r.funcionario.primeiro_nome.capitalize()
                    if nome_display not in pessoas:
                        pessoas.append(nome_display)
                        funcionarios.append(r.funcionario)
                        refs_funcionario.append(r.ref)

        # Bandeiras + ref
        for pattern, ref, nome in _BANDEIRAS_REFS:
            if pattern.search(texto):
                bandeiras.append(nome)
                if codigo_gateway is None:
                    codigo_gateway = ref
                break  # primeira bandeira encontrada é a prioritária

        # Valores monetários
        valores: list[float] = []
        for m in _RE_VALOR.finditer(texto):
            # grupos: 1=R$X, 2=X reais, 3=nota de X, 4=extenso
            raw_num = m.group(1) or m.group(2) or m.group(3)
            raw_ext = m.group(4)
            if raw_ext:
                v = _EXTENSO_PARA_FLOAT.get(raw_ext.lower())
                if v:
                    valores.append(v)
            elif raw_num:
                try:
                    valores.append(float(raw_num.replace(",", ".")))
                except ValueError:
                    pass

        return EntidadesVoz(
            pessoas=pessoas,
            funcionarios=funcionarios,
            bandeiras=bandeiras,
            valores_brl=valores,
            conta_sugerida=None,        # sempre None — aprendido durante calibração
            codigo_gateway=codigo_gateway,
            refs_funcionario=refs_funcionario,
        )

    # ── Descrição legível ─────────────────────────────────────────────────────

    @staticmethod
    def _descrever(tipo: TipoIntencao, entidades: EntidadesVoz) -> str:
        match tipo:
            case TipoIntencao.CONFIRMAR:
                return "Confirmação de lançamento por voz."
            case TipoIntencao.LANCAR_COMO_VALE:
                return "Forçar classificação como Vale (RH)."
            case TipoIntencao.MUDAR_BANDEIRA:
                bandeira = entidades.bandeiras[0] if entidades.bandeiras else "?"
                return f"Trocar bandeira/gateway para {bandeira}."
            case TipoIntencao.CORRIGIR_VALOR:
                v = f"R$ {entidades.valores_brl[0]:.2f}" if entidades.valores_brl else "?"
                return f"Corrigir valor para {v}."
            case TipoIntencao.CONTEXTO_PESSOA:
                pessoa = entidades.pessoas[0] if entidades.pessoas else "?"
                ref = entidades.refs_funcionario[0] if entidades.refs_funcionario else "?"
                val = (
                    f" | R$ {entidades.valores_brl[0]:.2f}"
                    if entidades.valores_brl else ""
                )
                return f"Dica de ouro: {pessoa} [Ref {ref}]{val} — conta aprendida no calibração"
            case TipoIntencao.CONTEXTO_BANDEIRA:
                b = entidades.bandeiras[0] if entidades.bandeiras else "?"
                ref = entidades.codigo_gateway or "?"
                return f"Dica de ouro: bandeira {b} (Ref {ref})"
            case TipoIntencao.EXPORTAR:
                return "Exportar sessão para ERP."
            case TipoIntencao.CANCELAR:
                return "Cancelar operação atual."
            case _:
                return "Intenção não identificada."
