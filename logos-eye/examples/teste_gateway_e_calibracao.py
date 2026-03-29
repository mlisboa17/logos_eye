#!/usr/bin/env python3
"""
Teste standalone: GatewaySelector + MasterMode (sem dependências externas).
Roda diretamente: python3 teste_gateway_e_calibracao.py
"""
import sys
import os
from unittest.mock import MagicMock, patch

# ── Mock de dependências externas ────────────────────────────────────────────
sys.modules["pydantic_settings"] = MagicMock()
sys.modules["pydantic"] = MagicMock()

# Mock de settings
mock_settings = MagicMock()
mock_settings.MODO_CALIBRACAO = True
mock_settings.MASTER_TELEGRAM_ID = 123456789
mock_settings.CALIBRACAO_META_TRANSACOES = 5  # meta baixa para teste
mock_settings.DIVERGENCE_THRESHOLD_BRL = 10.0

sys.modules["core"] = MagicMock()
sys.modules["core.config"] = MagicMock(settings=mock_settings)
sys.modules["core.logging"] = MagicMock()
sys.modules["core.database"] = MagicMock()

# Adiciona root ao path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ─────────────────────────────────────────────────────────────────────────────
# PARTE 1: GatewaySelector
# ─────────────────────────────────────────────────────────────────────────────

from services.gateway_selector import GatewaySelector, GatewayFamilia

def sep(titulo: str) -> None:
    print(f"\n{'─'*55}")
    print(f"  {titulo}")
    print('─'*55)

def ok(msg: str) -> None:
    print(f"  ✅  {msg}")

def fail(msg: str) -> None:
    print(f"  ❌  {msg}")
    sys.exit(1)

sep("TESTE 1 — Lookup por Ref direto")

casos_ref = [
    ("033", "Mastercard",      "1.01.03", GatewayFamilia.PAGBANK),
    ("035", "Visa Crédito",    "1.01.03", GatewayFamilia.PAGBANK),
    ("022", "PREMMIA CRÉDITO", "1.05",    GatewayFamilia.PREMMIA),
    ("014", "POS PAGPIX",      "1.04",    GatewayFamilia.PIX),
    ("020", "PIX PAGBANK",     "1.04",    GatewayFamilia.PIX),
    ("008", "American Express","1.01.03", GatewayFamilia.PAGBANK),
]

for ref, desc_esperada, conta_esperada, familia_esperada in casos_ref:
    r = GatewaySelector.por_ref(ref)
    assert r is not None, f"Ref {ref} não encontrado"
    assert r.codigo_conta == conta_esperada, f"Ref {ref}: conta {r.codigo_conta} != {conta_esperada}"
    assert r.familia == familia_esperada, f"Ref {ref}: familia {r.familia} != {familia_esperada}"
    assert r.confianca == 1.0
    ok(f"Ref {ref} → {r.descricao_oficial} | conta={r.codigo_conta} | confiança=100%")

sep("TESTE 2 — Lookup por texto livre (OCR)")

casos_texto = [
    ("PREMMIA CRÉDITO 150,00",  "1.05",    GatewayFamilia.PREMMIA, "022"),
    ("PREMMIA PIX",              "1.05",    GatewayFamilia.PREMMIA, "023"),
    ("PREMMIA DÉBITO",           "1.05",    GatewayFamilia.PREMMIA, "027"),
    ("POS PAGPIX 78,00",         "1.04",    GatewayFamilia.PIX,     "014"),
    ("PIX PAGBANK",              "1.04",    GatewayFamilia.PIX,     "020"),
    ("PAG VENDAS 200,00",        "1.04",    GatewayFamilia.PIX,     "014"),
    ("MANTRA 50,00",             "1.04",    GatewayFamilia.PIX,     "014"),
    ("Mastercard débito",        "1.01.03", GatewayFamilia.PAGBANK, "033"),
    ("Visa Electron",            "1.01.03", GatewayFamilia.PAGBANK, "031"),
    ("Elo Débito 90,00",         "1.01.03", GatewayFamilia.PAGBANK, "036"),
    ("Elo Crédito",              "1.01.03", GatewayFamilia.PAGBANK, "037"),
    ("Hipercard",                "1.01.03", GatewayFamilia.PAGBANK, "032"),
    ("Maestro",                  "1.01.03", GatewayFamilia.PAGBANK, "034"),
    ("American Express",         "1.01.03", GatewayFamilia.PAGBANK, "008"),
    ("Diners",                   "1.01.03", GatewayFamilia.PAGBANK, "009"),
    ("VISA CRÉDITO",             "1.01.03", GatewayFamilia.PAGBANK, "035"),
]

for texto, conta_esp, familia_esp, ref_esp in casos_texto:
    r = GatewaySelector.por_texto(texto)
    assert r.codigo_conta == conta_esp, f"'{texto}': conta {r.codigo_conta} != {conta_esp}"
    assert r.familia == familia_esp,    f"'{texto}': familia {r.familia} != {familia_esp}"
    assert r.ref == ref_esp,            f"'{texto}': ref {r.ref} != {ref_esp}"
    ok(f"'{texto}' → Ref {r.ref} | {r.descricao_oficial} | {r.codigo_conta}")

sep("TESTE 3 — Fallback (texto irreconhecível)")

r_fallback = GatewaySelector.por_texto("coisa aleatória sem bandeira")
assert r_fallback.ref == "033"
assert r_fallback.confianca == 0.30
ok(f"Fallback → Ref {r_fallback.ref} ({r_fallback.descricao_oficial}) | confiança={r_fallback.confianca:.0%}")

sep("TESTE 4 — refs_da_familia()")

premmia_refs = GatewaySelector.refs_da_familia(GatewayFamilia.PREMMIA)
pix_refs     = GatewaySelector.refs_da_familia(GatewayFamilia.PIX)
pagbank_refs = GatewaySelector.refs_da_familia(GatewayFamilia.PAGBANK)

assert set(premmia_refs) == {"022","023","024","025","026","027","028","029"}
assert set(pix_refs)     == {"014","020"}
assert len(pagbank_refs) == 9  # 008,009,031,032,033,034,035,036,037

ok(f"PREMMIA: {sorted(premmia_refs)}")
ok(f"PIX:     {sorted(pix_refs)}")
ok(f"PAGBANK: {sorted(pagbank_refs)}")

# ─────────────────────────────────────────────────────────────────────────────
# PARTE 2: MasterModeService
# ─────────────────────────────────────────────────────────────────────────────

from services.master_mode import MasterModeService

sep("TESTE 5 — MasterModeService inicialização")

svc = MasterModeService()
assert svc.ativo == True,  "Deveria estar ativo (MODO_CALIBRACAO=True)"
assert svc.master_id == 123456789
ok(f"Serviço ativo. Master ID = {svc.master_id}")

sep("TESTE 6 — deve_redirecionar()")

assert svc.deve_redirecionar(frentista_id := 999888777) == True
ok(f"frentista {frentista_id} → redirecionar=True ✓")

sep("TESTE 7 — criar_pergunta_ambiguidade()")

campos_mock = [
    {"campo": "bandeira",  "valor_ocr": "VISA",  "confianca": 0.68, "opcoes": ["VISA","MASTERCARD"], "codigo_sugerido": "1.01.03"},
    {"campo": "modalidade","valor_ocr": "CRED",  "confianca": 0.55, "opcoes": ["CRÉDITO","DÉBITO"],  "codigo_sugerido": "1.01.03"},
]

p = svc.criar_pergunta_ambiguidade(
    session_id="sess-abc123",
    frentista_telegram_id=999888777,
    frentista_nome="Carlos Frentista",
    campos_ambiguos=campos_mock,
)

assert p.tipo == "ambiguidade"
assert p.frentista_telegram_id == 999888777
assert p.respondida == False
assert len(p.id) == 8
assert "CALIBRAÇÃO" in p.mensagem_master
assert "Carlos Frentista" in p.mensagem_master
ok(f"Pergunta criada: id={p.id} | campos={len(campos_mock)}")
ok(f"Preview mensagem:\n{p.mensagem_master[:200]}...")

sep("TESTE 8 — criar_alerta_critico_master()")

alerta = svc.criar_alerta_critico_master(
    session_id="sess-abc123",
    frentista_telegram_id=999888777,
    frentista_nome="Carlos Frentista",
    alerta_mensagem="🚨 DIVERGÊNCIA DE R$ 45,00\nPrestado: 545,00 | Esperado: 500,00",
)

assert alerta.tipo == "alerta_critico"
assert "Alerta Crítico" in alerta.mensagem_master
assert "justificar_calibracao" in alerta.mensagem_master
ok(f"Alerta criado: id={alerta.id}")

sep("TESTE 9 — registrar_resposta() + contagem")

pendentes_antes = len(svc.listar_pendentes())
assert pendentes_antes == 2  # p + alerta

resp = svc.registrar_resposta(p.id, {"acao": "confirmado"})
assert resp is not None
assert resp.respondida == True

status = svc.get_status()
assert status.transacoes_validadas == 1
ok(f"Confirmação registrada. Progresso: {status.transacoes_validadas}/{status.meta_transacoes}")

pendentes_depois = len(svc.listar_pendentes())
assert pendentes_depois == 1
ok(f"Pendentes: {pendentes_antes} → {pendentes_depois} ✓")

sep("TESTE 10 — meta atingida")

# 4 respostas a mais para atingir meta=5
for i in range(4):
    fake_p = svc.criar_pergunta_ambiguidade(
        session_id=f"sess-x{i}",
        frentista_telegram_id=999,
        frentista_nome="Teste",
        campos_ambiguos=[{"campo": "x", "valor_ocr": "?", "confianca": 0.5, "opcoes": [], "codigo_sugerido": ""}],
    )
    svc.registrar_resposta(fake_p.id, {"acao": "confirmado"})

status = svc.get_status()
assert status.pode_desativar == True
assert status.percentual_concluido >= 100.0
ok(f"Meta atingida! {status.transacoes_validadas}/{status.meta_transacoes} = {status.percentual_concluido:.0f}%")
ok(str(status))

sep("TESTE 11 — mensagens formatadas")

msg_frentista = MasterModeService.mensagem_aguarde_frentista()
msg_confirm   = MasterModeService.mensagem_confirmado_frentista("sess-abc123")
assert "calibração" in msg_frentista.lower() or "Calibração" in msg_frentista
assert "sess-abc123" in msg_confirm
ok(f"Mensagem frentista: OK")
ok(f"Mensagem confirmação: OK")

# ─────────────────────────────────────────────────────────────────────────────
# RESUMO
# ─────────────────────────────────────────────────────────────────────────────

sep("✅ TODOS OS TESTES PASSARAM")
tabela = GatewaySelector.tabela_completa()
print(f"\n  Tabela GatewaySelector: {len(tabela)} Refs registradas")
for row in tabela:
    print(f"    Ref {row['ref']} | {row['descricao']:<30} | conta={row['codigo_conta']} | {row['familia']}")
print()
