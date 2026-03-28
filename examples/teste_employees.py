#!/usr/bin/env python3
"""
Teste standalone — EmployeeService (15 cenários).
python3 examples/teste_employees.py
"""
import sys, os
from unittest.mock import MagicMock
from dataclasses import dataclass as _dc

# ── Stub mínimo de pydantic (sem dependência externa) ──────────────────────
class _BaseModel:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)
    class Config:
        pass

def _Field(default=None, **kwargs): return default

_pydantic_mod = MagicMock()
_pydantic_mod.BaseModel = _BaseModel
_pydantic_mod.Field = _Field

_pydantic_settings_mod = MagicMock()
_pydantic_settings_mod.BaseSettings = _BaseModel

sys.modules["pydantic"]          = _pydantic_mod
sys.modules["pydantic_settings"] = _pydantic_settings_mod
sys.modules["core"]              = MagicMock()
sys.modules["core.config"]       = MagicMock(settings=MagicMock(
    MODO_CALIBRACAO=False, MASTER_TELEGRAM_ID=123456789,
))
sys.modules["core.logging"]      = MagicMock()
sys.modules["core.logging"].get_logger = lambda _: MagicMock()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.employee_service import EmployeeService, MATCH_THRESHOLD
from models.employees import get_por_ref, get_todos

def sep(t): print(f"\n{'─'*60}\n  {t}\n{'─'*60}")
def ok(m):  print(f"  ✅  {m}")
def fail(m): print(f"  ❌  {m}"); sys.exit(1)

svc = EmployeeService(company_id="posto_real")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 01 — Alias exato: WANDERSON → Ref 00023")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("WANDERSON")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00023", f"Ref esperado 00023, obtido {r.ref}"
assert r.metodo == "alias_exato"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 02 — Fuzzy: 'Italo' → JOSÉ ITALO DA SILVA JERONIMO (Ref 00013)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("Italo")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00013", f"Ref esperado 00013, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 03 — Substring: 'Alberis' → ALBERIS HENRIQUE DA SILVA MASSA (Ref 00008)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("Alberis")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00008", f"Ref esperado 00008, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 04 — Alias exato minúsculo: 'ryan' → RYAN HENRIQUE SILVA DE AZEVEDO (Ref 00047)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("ryan")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00047", f"Ref esperado 00047, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 05 — Fuzzy com acento: 'Ailton' → AILTON LUIZ DA SILVA (Ref 00007)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("Ailton")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00007", f"Ref esperado 00007, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 06 — Alias exato: 'CAIO' → CAIO VICTOR ROCHA DA SILVA (Ref 00019)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("CAIO")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00019", f"Ref esperado 00019, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 07 — Fuzzy: 'Leandro' → LEANDRO VINICIUS DA SILVA GONÇALVES (Ref 00034)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("Leandro")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00034", f"Ref esperado 00034, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 08 — Fuzzy: 'Jeymerson' → JEYMERSON VITOR MEDEIROS DA SILVA (Ref 00012)")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("Jeymerson")
assert r.identificado, f"Esperava identificado, conf={r.confianca:.0%}"
assert r.ref == "00012", f"Ref esperado 00012, obtido {r.ref}"
ok(f"{r}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 09 — identificar_por_ref: '23' → Ref 00023 (Wanderson)")
# ─────────────────────────────────────────────────────────────────────────────

func = svc.identificar_por_ref("23")
assert func is not None, "Esperava encontrar Ref 00023"
assert func.ref == "00023"
assert "WANDERSON" in func.nome_completo
ok(f"[Ref {func.ref}] {func.nome_completo}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 10 — identificar_por_ref: '7' → Ref 00007 (Ailton)")
# ─────────────────────────────────────────────────────────────────────────────

func = svc.identificar_por_ref("7")
assert func is not None, "Esperava encontrar Ref 00007"
assert func.ref == "00007"
ok(f"[Ref {func.ref}] {func.nome_completo}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 11 — extrair_de_texto: bloco OCR com múltiplos nomes")
# ─────────────────────────────────────────────────────────────────────────────

bloco = "Wanderson 20,00  Leandro 50,00  Caio 30,00"
resultados = svc.extrair_de_texto(bloco)
refs_encontrados = {r.ref for r in resultados}
assert "00023" in refs_encontrados, f"Wanderson não encontrado: {refs_encontrados}"
assert "00034" in refs_encontrados, f"Leandro não encontrado: {refs_encontrados}"
assert "00019" in refs_encontrados, f"Caio não encontrado: {refs_encontrados}"
ok(f"Extraídos: {[str(r) for r in resultados]}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 12 — identificar_multiplos: top-3 para 'Jose'")
# ─────────────────────────────────────────────────────────────────────────────

resultados_multi = svc.identificar_multiplos("Jose", top_n=3)
assert len(resultados_multi) >= 1, "Esperava ao menos 1 candidato"
# JOSÉ aparece em Ref 00013 e 00014
refs_multi = [r.ref for r in resultados_multi]
assert any(r in ("00013", "00014") for r in refs_multi), \
    f"Esperava Ref 00013 ou 00014 nos candidatos: {refs_multi}"
ok(f"Top-3 para 'Jose': {[f'[{r.ref}] {r.funcionario.primeiro_nome} ({r.confianca:.0%})' for r in resultados_multi]}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 13 — Nome desconhecido com candidatos: 'Zezinho'")
# ─────────────────────────────────────────────────────────────────────────────

nd = svc.montar_nome_desconhecido("Zezinho", session_id="sess-test-001")
assert nd.texto_ocr == "Zezinho"
assert "Não reconhecido" in nd.mensagem_master or "não reconhecido" in nd.mensagem_master.lower() \
    or "OCR leu" in nd.mensagem_master
ok(f"Mensagem gerada ({len(nd.mensagem_master)} chars):\n{nd.mensagem_master[:250]}...")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 14 — Nome totalmente desconhecido: 'XXXXXXXXXXX'")
# ─────────────────────────────────────────────────────────────────────────────

r = svc.identificar("XXXXXXXXXXX")
assert not r.identificado, "Nome fictício não deveria ser identificado"
ok(f"Corretamente não identificado: conf={r.confianca:.0%}")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 15 — Neutro: sem conta_sugerida hardcoded")
# ─────────────────────────────────────────────────────────────────────────────

# Nenhum funcionário deve ter conta associada no modelo — isso é aprendido durante calibração
todos = get_todos("posto_real")
assert len(todos) == 13, f"Esperava 13 funcionários, obtido {len(todos)}"
for f in todos:
    # O modelo Funcionario não tem campo conta — só ref + nome_completo
    assert hasattr(f, "ref")
    assert hasattr(f, "nome_completo")
    assert not hasattr(f, "conta") or getattr(f, "conta", None) is None
ok(f"13 funcionários cadastrados. Nenhum com conta hardcoded ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("✅ 15/15 TESTES PASSARAM — EmployeeService OK")
# ─────────────────────────────────────────────────────────────────────────────

print("""
  ┌────────────────────────────────────────────────────────────┐
  │            EMPLOYEE SERVICE — LOGOS EYE ALFA               │
  ├────────────────────────────────────────────────────────────┤
  │  Matching   │ 3 camadas: alias_exato → fuzzy → substring   │
  │  Threshold  │ 0.72 (aceitar) / 0.88 (alta confiança)       │
  │  Cadastro   │ 13 funcionários — Posto Real                  │
  │  Neutro     │ Nenhuma associação nome→conta hardcoded       │
  │  Aprendizado│ Conta sugerida apenas via Modo Calibração     │
  └────────────────────────────────────────────────────────────┘
""")
