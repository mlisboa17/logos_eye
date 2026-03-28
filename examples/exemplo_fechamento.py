#!/usr/bin/env python3
"""
exemplo_fechamento.py
─────────────────────
Demonstração do pipeline completo do Logos Eye:

  Texto OCR → ExtractionService → AccountingService → AuditService → AutomationService → JSON

Casos cobertos:
  1. 'Wanderson 20,00'         → 2.03.01.016 (Reembolso Moto)
  2. 'Folguista 50,00'         → 2.03.02.023 (RH)
  3. 'Jeymerson 80,00'         → 2.03.02.008 (Diária/Hora Extra)
  4. 'Lacre SA 35,00'          → 2.03.01.002.002 (Manutenção Bico/Bomba)
  5. 'Moises 200,00'           → 2.02.02 (Presidência - Pendente)
  6. 'PosPix 1500,00'          → 1.01.02.003 (PagBank PIX)
  7. 'PAG VENDAS 800,00'       → 1.01.02.003 (PagBank PIX)
  8. Divergência R$ 50 crítica → AlertaCritico ativado
"""
import sys
import json
import os
from datetime import date
from pathlib import Path

# ── Ajusta PYTHONPATH para rodar diretamente sem instalar ──
sys.path.insert(0, str(Path(__file__).parent.parent))

# ── Mock das dependências externas (sem precisar instalar) ────────────────────
# Simula core.config sem criar o arquivo .env
import types

_fake_settings = types.SimpleNamespace(
    APP_NAME="Logos Eye",
    APP_VERSION="0.1.0-alfa",
    DIVERGENCE_THRESHOLD_BRL=10.0,
    AMBIGUITY_CONFIDENCE_THRESHOLD=0.75,
    OCR_ENGINE="paddleocr",
    OCR_LANGUAGE="pt",
    OCR_USE_GPU=False,
)

import unittest.mock as mock
sys.modules["core.config"] = mock.MagicMock(settings=_fake_settings)
sys.modules["core.logging"] = mock.MagicMock(
    get_logger=lambda name=None: __import__("logging").getLogger(name or "logos_eye")
)

# Agora importa os módulos do projeto
from models.accounts import PlanoDeContas, AccountCode
from services.vision.extraction_service import ExtractionService, FechamentoCaixa
from services.accounting_service import AccountingService, AccountingEntry
from services.audit_service import AuditService, SituacaoConferencia
from services.erp.automation_service import AutomationService

# ─── Helpers de saída ─────────────────────────────────────────────────────────

SEP = "═" * 60


def titulo(t: str) -> None:
    print(f"\n{SEP}\n  {t}\n{SEP}")


def ok(label: str, valor) -> None:
    print(f"  ✅  {label}: {valor}")


def alerta(label: str, valor) -> None:
    print(f"  ⚠️   {label}: {valor}")


def erro(label: str, valor) -> None:
    print(f"  ❌  {label}: {valor}")


# ─── Instâncias ───────────────────────────────────────────────────────────────

extractor = ExtractionService()
accounting = AccountingService()
auditor = AuditService()
automator = AutomationService()


# ══════════════════════════════════════════════════════════════════════════════
#  TESTE 1 — Classificação de texto simples (sem OCR completo)
# ══════════════════════════════════════════════════════════════════════════════

titulo("TESTE 1 — classificar_texto (casos unitários)")

CASOS = [
    ("Wanderson 20,00",         20.00,  "2.03.01.016"),
    ("Folguista 50,00",         50.00,  "2.03.02.023"),
    ("Jeymerson 80,00",         80.00,  "2.03.02.008"),
    ("Lacre SA 35,00",          35.00,  "2.03.01.002.002"),
    ("Moises 200,00",          200.00,  "2.02.02"),
    ("PosPix 1500,00",        1500.00,  "1.01.02.003"),
    ("PAG VENDAS 800,00",      800.00,  "1.01.02.003"),
    ("MANTRA 320,00",          320.00,  "1.01.02.003"),
    ("Leandro dia 60,00",       60.00,  "2.03.02.008"),
    ("Pedreiro conserto 90,00", 90.00,  "2.03.01.020"),
]

resultados_caso1 = []
for texto, valor, codigo_esperado in CASOS:
    entry = accounting.classificar_texto(texto, valor)
    correto = entry.codigo_conta == codigo_esperado
    fn = ok if correto else erro
    fn(
        f"'{texto}'",
        f"→ {entry.codigo_conta}  ({entry.descricao_conta}) "
        f"[conf={entry.confianca:.2f}, método={entry.metodo_match}]",
    )
    resultados_caso1.append({
        "input": texto,
        "valor": valor,
        "codigo_esperado": codigo_esperado,
        "codigo_obtido": entry.codigo_conta,
        "descricao_conta": entry.descricao_conta,
        "confianca": entry.confianca,
        "metodo_match": entry.metodo_match,
        "requer_confirmacao": entry.requer_confirmacao,
        "requer_justificativa": entry.requer_justificativa,
        "correto": correto,
    })


# ══════════════════════════════════════════════════════════════════════════════
#  TESTE 2 — Pipeline completo (texto OCR simulado)
# ══════════════════════════════════════════════════════════════════════════════

titulo("TESTE 2 — Pipeline completo com texto OCR simulado")

TEXTO_OCR_SIMULADO = """
Responsavel: Carlos
Data: 28/03/2026
Total Vendas: 5200,00

PosPix 1500,00
PAG VENDAS 800,00
Cartão Débito Visa 650,00
Cartão Crédito Master 420,00
Dinheiro 1100,00
Moedas 45,00
Wanderson abastecimento 20,00
Folguista Pedro 50,00
Jeymerson dia 80,00
Lacre SA bomba 3 35,00
Moises adiantamento 200,00
Vale João 30,00
Total Prestado 4900,00
"""

print("\n  [Extração]")
fc = extractor.extrair(TEXTO_OCR_SIMULADO)
ok("Responsável",    fc.responsavel)
ok("Data",           fc.data)
ok("Total Vendas",   f"R$ {fc.total_vendas:.2f}" if fc.total_vendas else "não encontrado")
ok("Total Prestado", f"R$ {fc.total_prestado:.2f}" if fc.total_prestado else "não encontrado")
ok("Notas",          f"{len(fc.notas)} entradas")
ok("Cartões",        f"{len(fc.cartoes)} entradas")
ok("Espécie Dinheiro", f"R$ {fc.especie_dinheiro:.2f}")
ok("Espécie Moedas",   f"R$ {fc.especie_moedas:.2f}")
ok("Vales",            f"R$ {fc.vales:.2f}")
if fc.avisos_extracao:
    for av in fc.avisos_extracao:
        alerta("Aviso extração", av)

print("\n  [Contabilização]")
SESSION_ID = "SESS_TESTE_001"
fc_cont = accounting.contabilizar_fechamento(fc, session_id=SESSION_ID)
ok("Entradas mapeadas", len(fc_cont.entradas))
ok("Total mapeado",     f"R$ {fc_cont.total_mapeado:.2f}")

nao_class = [e for e in fc_cont.entradas if e.codigo_conta == "NAO_CLASSIFICADO"]
if nao_class:
    for e in nao_class:
        erro("Não classificado", e.descricao_original)
else:
    ok("Classificação", "100% das entradas classificadas")

print("\n  [Auditoria]")
resultado_audit = auditor.conferir(fc_cont)
situacao_icon = "✅" if resultado_audit.situacao.value == "OK" else (
    "⚠️" if "SOBRA" in resultado_audit.situacao.value or "FALTA" in resultado_audit.situacao.value
    else "🚨"
)
print(f"  {situacao_icon}  Situação: {resultado_audit.situacao.value}")
ok("Diferença",     f"R$ {resultado_audit.diferenca:+.2f}")
ok("Prestado calc", f"R$ {resultado_audit.soma_prestado:.2f}")
ok("Total Vendas",  f"R$ {resultado_audit.total_vendas:.2f}")
for obs in resultado_audit.observacoes:
    alerta("Obs", obs)

if resultado_audit.is_critico:
    print("\n  🚨 MENSAGEM PARA O FRENTISTA NO TELEGRAM:")
    print("  " + resultado_audit.alerta.mensagem_bot.replace("\n", "\n  "))

print("\n  [Automação ERP]")
payload = automator.preparar_payload(fc_cont, data_referencia=fc.data)
ok("Lançamentos cartão",   len(payload.lancamentos_cartao))
ok("Lançamentos despesa",  len(payload.lancamentos_despesa))
ok("Total cartões",        f"R$ {payload.resumo['total_valor_cartoes']:.2f}")
ok("Total despesas",       f"R$ {payload.resumo['total_valor_despesas']:.2f}")

print("\n  Exemplo de card gerado:")
if payload.lancamentos_cartao:
    card = payload.lancamentos_cartao[0]
    for k, v in card.to_dict().items():
        print(f"    {k}: {v}")


# ══════════════════════════════════════════════════════════════════════════════
#  TESTE 3 — Alerta Crítico (divergência > R$ 10)
# ══════════════════════════════════════════════════════════════════════════════

titulo("TESTE 3 — Alerta Crítico (diferença R$ 50)")

TEXTO_DIVERGENTE = """
Total Vendas: 1000,00
Dinheiro 500,00
PosPix 450,00
"""
# Prestado = 950 | Vendas = 1000 → falta R$ 50 → ALERTA CRÍTICO

fc2 = extractor.extrair(TEXTO_DIVERGENTE)
fc2_cont = accounting.contabilizar_fechamento(fc2, session_id="SESS_DIV_001")
resultado_div = auditor.conferir(fc2_cont, frentista_telegram_id=123456)

ok("Situação",   resultado_div.situacao.value)
ok("Diferença",  f"R$ {resultado_div.diferenca:+.2f}")
ok("É crítico?", resultado_div.is_critico)
if resultado_div.alerta:
    ok("Mensagem bot (preview)",
       resultado_div.alerta.mensagem_bot[:80] + "...")


# ══════════════════════════════════════════════════════════════════════════════
#  OUTPUT JSON — Caso 'Wanderson 20,00'
# ══════════════════════════════════════════════════════════════════════════════

titulo("JSON FINAL — 'Wanderson 20,00'")

entry_wanderson = accounting.classificar_texto("Wanderson 20,00", 20.00)
json_wanderson = json.dumps(entry_wanderson.to_dict(), ensure_ascii=False, indent=2)
print(json_wanderson)


# ══════════════════════════════════════════════════════════════════════════════
#  SUMÁRIO
# ══════════════════════════════════════════════════════════════════════════════

titulo("SUMÁRIO DOS TESTES")

total = len(CASOS)
corretos = sum(1 for r in resultados_caso1 if r["correto"])
print(f"\n  Classificação unitária: {corretos}/{total} corretos")

if corretos == total:
    print("\n  ✅  TODOS OS TESTES PASSARAM\n")
else:
    falhos = [r for r in resultados_caso1 if not r["correto"]]
    print(f"\n  ❌  {len(falhos)} TESTE(S) FALHARAM:")
    for f in falhos:
        print(f"     '{f['input']}' → esperado {f['codigo_esperado']}, "
              f"obtido {f['codigo_obtido']}")
    print()

print(SEP)
