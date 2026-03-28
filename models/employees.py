# models/employees.py
"""
Cadastro neutro de funcionários — Posto Real / Grupo Lisboa.

REGRA FUNDAMENTAL:
  Nenhum funcionário possui associação contábil pré-definida aqui.
  O sistema apenas IDENTIFICA quem é a pessoa.
  A classificação contábil é aprendida durante o MODO_CALIBRACAO
  ou sugerida pela IA apenas com alta confiança baseada no histórico real.

Estrutura:
  ref           → ID oficial do colaborador (ex: "00014")
  nome_completo → nome completo conforme folha
  aliases       → variações de escrita aceitas pelo OCR
                  (geradas automaticamente + podem ser enriquecidas)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Funcionario:
    ref: str                        # "00014" — ID oficial
    nome_completo: str              # nome conforme folha de pagamento
    company_id: str = "posto_real"  # multi-tenant
    ativo: bool = True

    @property
    def primeiro_nome(self) -> str:
        """Primeiro nome (mais provável de aparecer no papel)."""
        return self.nome_completo.split()[0].upper()

    @property
    def segundo_nome(self) -> str:
        """Segundo nome (apelido comum em NE: 'Ítalo', 'Ryan', etc.)."""
        partes = self.nome_completo.split()
        return partes[1].upper() if len(partes) > 1 else self.primeiro_nome

    @property
    def aliases(self) -> list[str]:
        """
        Variações que o OCR pode encontrar escritas à mão.
        Inclui: primeiro nome, segundo nome, abreviações comuns.
        """
        partes = self.nome_completo.upper().split()
        resultado = []
        # Todos os fragmentos do nome
        resultado.extend(partes)
        # Primeiro + último (forma completa abreviada)
        if len(partes) >= 2:
            resultado.append(f"{partes[0]} {partes[-1]}")
        # Apenas primeiro nome
        resultado.append(partes[0])
        return list(dict.fromkeys(resultado))  # dedup mantendo ordem

    def __str__(self) -> str:
        status = "✓" if self.ativo else "✗"
        return f"[{self.ref}] {self.nome_completo} {status}"


# ─── Cadastro oficial do Posto Real ──────────────────────────────────────────
# NEUTRO: nenhuma associação contábil.
# A IA aprende durante o Modo de Calibração.

FUNCIONARIOS_POSTO_REAL: list[Funcionario] = [
    Funcionario(ref="00007", nome_completo="AILTON LUIZ DA SILVA"),
    Funcionario(ref="00008", nome_completo="ALBERIS HENRIQUE DA SILVA MASSA"),
    Funcionario(ref="00012", nome_completo="JEYMERSON VITOR MEDEIROS DA SILVA"),
    Funcionario(ref="00013", nome_completo="JOSÉ ITALO DA SILVA JERONIMO"),
    Funcionario(ref="00014", nome_completo="JOSÉ MACIEL SILVESTRE DA SILVA"),
    Funcionario(ref="00017", nome_completo="RONALDO ALVES DOS SANTOS"),
    Funcionario(ref="00019", nome_completo="CAIO VICTOR ROCHA DA SILVA"),
    Funcionario(ref="00023", nome_completo="WANDERSON DA SILVA"),
    Funcionario(ref="00034", nome_completo="LEANDRO VINICIUS DA SILVA GONÇALVES"),
    Funcionario(ref="00037", nome_completo="LENILSON MIGUEL ARAÚJO DE LIMA"),
    Funcionario(ref="00043", nome_completo="PEDRO GABRIEL SIMOES DO NASCIMENTO"),
    Funcionario(ref="00045", nome_completo="DOUGLAS HENRIQUE CABRAL ISIDRO ARAUJO"),
    Funcionario(ref="00047", nome_completo="RYAN HENRIQUE SILVA DE AZEVEDO"),
]

# Índices de acesso rápido
_POR_REF:  dict[str, Funcionario] = {f.ref: f for f in FUNCIONARIOS_POSTO_REAL}
_POR_NOME: dict[str, Funcionario] = {f.nome_completo: f for f in FUNCIONARIOS_POSTO_REAL}


def get_por_ref(ref: str) -> Optional[Funcionario]:
    """Busca exata por Ref (ex: '00023')."""
    return _POR_REF.get(ref.zfill(5))


def get_todos(company_id: str = "posto_real") -> list[Funcionario]:
    """Retorna todos os funcionários ativos da empresa."""
    return [f for f in FUNCIONARIOS_POSTO_REAL if f.company_id == company_id and f.ativo]


def get_todos_aliases() -> dict[str, Funcionario]:
    """
    Mapa completo alias → Funcionario.
    Usado pelo EmployeeService para fuzzy matching.
    """
    mapa: dict[str, Funcionario] = {}
    for func in FUNCIONARIOS_POSTO_REAL:
        if func.ativo:
            for alias in func.aliases:
                mapa[alias.upper()] = func
    return mapa


# Alias para compatibilidade com código que usa "Employee"
Employee = Funcionario
