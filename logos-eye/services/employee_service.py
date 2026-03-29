# services/employee_service.py
"""
EmployeeService — Identificação de funcionários por similaridade de texto.

RESPONSABILIDADE ÚNICA:
  "Quem é essa pessoa escrita no papel?"

O serviço NÃO classifica contabilmente. Apenas responde:
  → "O texto 'Italo' corresponde a JOSÉ ITALO DA SILVA JERONIMO (Ref 00013)"
  → "O texto 'Wanderson' corresponde a WANDERSON DA SILVA (Ref 00023)"
  → "O texto 'Zeizinho' não está no cadastro → escalar para Master"

Algoritmo de matching (3 camadas):
  1. Exato (normalizado): "WANDERSON" == "WANDERSON DA SILVA" → alias match
  2. Fuzzy (difflib):     "Alberis" → "ALBERIS HENRIQUE..." (ratio ≥ threshold)
  3. Substring:          "Italo" em "JOSÉ ITALO DA SILVA JERONIMO"

Threshold padrão: 0.72 (72% de similaridade mínima).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Optional

from models.employees import (
    Funcionario,
    FUNCIONARIOS_POSTO_REAL,
    get_por_ref,
    get_todos,
    get_todos_aliases,
)
from core.logging import get_logger

logger = get_logger(__name__)

# ─── Configuração ─────────────────────────────────────────────────────────────

MATCH_THRESHOLD      = 0.72   # similaridade mínima para aceitar match fuzzy
MATCH_THRESHOLD_ALTO = 0.88   # confiança "alta" — sistema sugere sem perguntar
MATCH_SUBSTRING_MIN  = 4      # mínimo de caracteres para aceitar substring match


# ─── Resultado de Identificação ───────────────────────────────────────────────

@dataclass
class ResultadoIdentificacao:
    funcionario: Optional[Funcionario]
    confianca: float                   # 0.0 – 1.0
    metodo: str                        # "alias_exato" | "fuzzy" | "substring" | "nao_encontrado"
    texto_original: str                # o que o OCR leu
    texto_normalizado: str             # após normalização

    @property
    def identificado(self) -> bool:
        return self.funcionario is not None and self.confianca >= MATCH_THRESHOLD

    @property
    def confianca_alta(self) -> bool:
        return self.confianca >= MATCH_THRESHOLD_ALTO

    @property
    def ref(self) -> Optional[str]:
        return self.funcionario.ref if self.funcionario else None

    def __str__(self) -> str:
        if not self.identificado:
            return f"❓ '{self.texto_original}' → NÃO IDENTIFICADO (conf: {self.confianca:.0%})"
        return (
            f"✅ '{self.texto_original}' → {self.funcionario.nome_completo} "
            f"[Ref {self.ref}] via {self.metodo} (conf: {self.confianca:.0%})"
        )


# ─── Nome desconhecido (para escalonamento) ───────────────────────────────────

@dataclass
class NomeDesconhecido:
    texto_ocr: str
    session_id: str
    company_id: str
    candidatos: list[tuple[Funcionario, float]]   # [(func, similarity), ...]
    mensagem_master: str

    @property
    def tem_candidatos(self) -> bool:
        return len(self.candidatos) > 0


# ─── EmployeeService ──────────────────────────────────────────────────────────

class EmployeeService:
    """
    Identifica funcionários a partir de texto bruto do OCR ou voz.

    Uso:
        svc = EmployeeService()
        r = svc.identificar("Italo")
        # r.funcionario → JOSÉ ITALO DA SILVA JERONIMO
        # r.ref         → "00013"
        # r.confianca   → 0.91
    """

    def __init__(self, company_id: str = "posto_real") -> None:
        self.company_id = company_id
        self._aliases = get_todos_aliases()   # cache alias → Funcionario
        self._funcionarios = get_todos(company_id)
        logger.info(
            "[EmployeeService] Inicializado: empresa=%s | %d funcionários",
            company_id, len(self._funcionarios),
        )

    # ── Método principal ──────────────────────────────────────────────────────

    def identificar(self, texto: str) -> ResultadoIdentificacao:
        """
        Tenta identificar o funcionário pelo texto.
        Retorna ResultadoIdentificacao mesmo se não encontrado.
        """
        texto_norm = _normalizar(texto)

        if not texto_norm or len(texto_norm) < 3:
            return ResultadoIdentificacao(
                funcionario=None, confianca=0.0,
                metodo="texto_curto_demais",
                texto_original=texto, texto_normalizado=texto_norm,
            )

        # Camada 1: alias exato
        resultado = self._match_alias_exato(texto_norm, texto)
        if resultado:
            return resultado

        # Camada 2: fuzzy similarity
        resultado = self._match_fuzzy(texto_norm, texto)
        if resultado and resultado.confianca >= MATCH_THRESHOLD:
            return resultado

        # Camada 3: substring
        resultado_sub = self._match_substring(texto_norm, texto)
        if resultado_sub and resultado_sub.confianca >= MATCH_THRESHOLD:
            # Prefere fuzzy se a confiança for maior
            if resultado and resultado.confianca >= resultado_sub.confianca:
                return resultado
            return resultado_sub

        # Retorna melhor resultado mesmo abaixo do threshold (para candidatos)
        melhor = resultado or resultado_sub
        if melhor:
            return melhor

        return ResultadoIdentificacao(
            funcionario=None, confianca=0.0,
            metodo="nao_encontrado",
            texto_original=texto, texto_normalizado=texto_norm,
        )

    def identificar_multiplos(self, texto: str, top_n: int = 3) -> list[ResultadoIdentificacao]:
        """
        Retorna os top_n melhores matches, útil para o teclado de candidatos.
        """
        texto_norm = _normalizar(texto)
        scores: list[tuple[float, Funcionario, str]] = []

        for func in self._funcionarios:
            melhor_score = 0.0
            metodo = "fuzzy"
            # Testa contra cada alias
            for alias in func.aliases:
                alias_norm = _normalizar(alias)
                score = SequenceMatcher(None, texto_norm, alias_norm).ratio()
                if score > melhor_score:
                    melhor_score = score
                    metodo = "fuzzy"
                # Substring
                if len(texto_norm) >= MATCH_SUBSTRING_MIN and texto_norm in alias_norm:
                    sub_score = len(texto_norm) / len(alias_norm)
                    if sub_score > melhor_score:
                        melhor_score = sub_score
                        metodo = "substring"

            if melhor_score > 0.30:
                scores.append((melhor_score, func, metodo))

        scores.sort(key=lambda x: x[0], reverse=True)
        return [
            ResultadoIdentificacao(
                funcionario=func,
                confianca=score,
                metodo=metodo,
                texto_original=texto,
                texto_normalizado=texto_norm,
            )
            for score, func, metodo in scores[:top_n]
        ]

    # ── Identificar por Ref direto ────────────────────────────────────────────

    def identificar_por_ref(self, ref: str) -> Optional[Funcionario]:
        """Lookup exato por Ref (ex: '23' → '00023')."""
        return get_por_ref(ref.zfill(5))

    # ── Escalonar nome desconhecido para o Master ─────────────────────────────

    def montar_nome_desconhecido(
        self,
        texto_ocr: str,
        session_id: str,
    ) -> NomeDesconhecido:
        """
        Quando o nome não está na lista: monta mensagem para o Master
        com os candidatos mais próximos.
        """
        candidatos_raw = self.identificar_multiplos(texto_ocr, top_n=3)
        candidatos = [
            (r.funcionario, r.confianca)
            for r in candidatos_raw
            if r.funcionario and r.confianca > 0.40
        ]

        linhas = [
            f"❓ *Nome não reconhecido no cadastro*",
            f"📝 OCR leu: `{texto_ocr}`",
            f"📋 Sessão: `{session_id}`",
            "",
        ]

        if candidatos:
            linhas.append("*Candidatos mais próximos:*")
            for i, (func, conf) in enumerate(candidatos, 1):
                linhas.append(
                    f"  {i}. [{func.ref}] {func.nome_completo} ({conf:.0%})"
                )
            linhas += [
                "",
                "Responda com:",
                "  /associar_operador <session_id> <ref> — associar a existente",
                "  /cadastrar_operador <ref> <nome_completo> — cadastrar novo",
            ]
        else:
            linhas += [
                "Nenhum candidato próximo encontrado.",
                "",
                "Responda com:",
                "  /cadastrar_operador <ref_novo> <nome_completo>",
            ]

        return NomeDesconhecido(
            texto_ocr=texto_ocr,
            session_id=session_id,
            company_id=self.company_id,
            candidatos=candidatos,
            mensagem_master="\n".join(linhas),
        )

    # ── Extrair nomes de um texto livre (OCR de bloco) ────────────────────────

    def extrair_de_texto(self, texto: str) -> list[ResultadoIdentificacao]:
        """
        Tenta identificar funcionários em um texto livre (ex: linha completa do OCR).
        Usa tokenização por palavra e por par de palavras.
        """
        tokens = re.findall(r"[A-ZÀ-Ú][a-zà-ú]+|[A-ZÀ-Ú]{2,}", texto)
        vistos: set[str] = set()
        resultados: list[ResultadoIdentificacao] = []

        for token in tokens:
            if len(token) < 3 or token in vistos:
                continue
            vistos.add(token)
            r = self.identificar(token)
            if r.identificado:
                resultados.append(r)

        # Tenta pares de palavras também
        palavras = texto.split()
        for i in range(len(palavras) - 1):
            par = f"{palavras[i]} {palavras[i+1]}"
            if par in vistos:
                continue
            vistos.add(par)
            r = self.identificar(par)
            if r.identificado and r.confianca > 0.80:
                resultados.append(r)

        # Remove duplicatas pelo mesmo funcionário (mantém maior confiança)
        melhor_por_func: dict[str, ResultadoIdentificacao] = {}
        for r in resultados:
            ref = r.ref or "?"
            if ref not in melhor_por_func or r.confianca > melhor_por_func[ref].confianca:
                melhor_por_func[ref] = r

        return list(melhor_por_func.values())

    # ── Camadas de matching (privadas) ────────────────────────────────────────

    def _match_alias_exato(self, texto_norm: str, texto_orig: str) -> Optional[ResultadoIdentificacao]:
        func = self._aliases.get(texto_norm)
        if func:
            return ResultadoIdentificacao(
                funcionario=func, confianca=1.0,
                metodo="alias_exato",
                texto_original=texto_orig, texto_normalizado=texto_norm,
            )
        return None

    def _match_fuzzy(self, texto_norm: str, texto_orig: str) -> Optional[ResultadoIdentificacao]:
        melhor_score = 0.0
        melhor_func: Optional[Funcionario] = None

        for func in self._funcionarios:
            for alias in func.aliases:
                alias_norm = _normalizar(alias)
                score = SequenceMatcher(None, texto_norm, alias_norm).ratio()
                if score > melhor_score:
                    melhor_score = score
                    melhor_func = func

        if melhor_func and melhor_score > 0.0:
            return ResultadoIdentificacao(
                funcionario=melhor_func, confianca=melhor_score,
                metodo="fuzzy",
                texto_original=texto_orig, texto_normalizado=texto_norm,
            )
        return None

    def _match_substring(self, texto_norm: str, texto_orig: str) -> Optional[ResultadoIdentificacao]:
        if len(texto_norm) < MATCH_SUBSTRING_MIN:
            return None

        melhor_score = 0.0
        melhor_func: Optional[Funcionario] = None

        for func in self._funcionarios:
            for alias in func.aliases:
                alias_norm = _normalizar(alias)
                if texto_norm in alias_norm:
                    # Score = proporção do texto encontrado no alias
                    score = len(texto_norm) / len(alias_norm)
                    # Bonus se é o primeiro nome (mais informativo)
                    if alias_norm == _normalizar(func.primeiro_nome):
                        score = min(1.0, score + 0.15)
                    if score > melhor_score:
                        melhor_score = score
                        melhor_func = func

        if melhor_func:
            return ResultadoIdentificacao(
                funcionario=melhor_func, confianca=melhor_score,
                metodo="substring",
                texto_original=texto_orig, texto_normalizado=texto_norm,
            )
        return None


# ─── Utilitários ──────────────────────────────────────────────────────────────

def _normalizar(texto: str) -> str:
    """
    Normaliza texto para comparação:
    - Remove acentos
    - Uppercase
    - Remove pontuação/números
    - Colapsa espaços
    """
    nfkd = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    apenas_letras = re.sub(r"[^A-Za-z\s]", " ", sem_acento)
    return " ".join(apenas_letras.upper().split())


# ─── Singleton global ─────────────────────────────────────────────────────────
employee_service = EmployeeService(company_id="posto_real")
