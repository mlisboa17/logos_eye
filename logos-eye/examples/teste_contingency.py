#!/usr/bin/env python3
"""
Teste standalone — ContingencyService (12 cenários).
python3 teste_contingency.py
"""
import sys, os
from unittest.mock import MagicMock
from datetime import time

sys.modules["pydantic_settings"] = MagicMock()
sys.modules["pydantic"]          = MagicMock()
sys.modules["core"]              = MagicMock()
sys.modules["core.config"]       = MagicMock(settings=MagicMock(
    MODO_CALIBRACAO=True, MASTER_TELEGRAM_ID=123456789,
))
sys.modules["core.logging"]      = MagicMock()
sys.modules["core.logging"].get_logger = lambda _: MagicMock()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.contingency_service import (
    ContingencyService, AuditStatus, PostItDigital, SugestaoPreditiva
)

def sep(t): print(f"\n{'─'*60}\n  {t}\n{'─'*60}")
def ok(m):  print(f"  ✅  {m}")
def fail(m): print(f"  ❌  {m}"); sys.exit(1)

svc = ContingencyService()
CID = "posto_real"

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 1A — Escalonamento: criar ItemAuditoria")
# ─────────────────────────────────────────────────────────────────────────────

item = svc.escalar_para_master(
    session_id="sess-001",
    company_id=CID,
    frentista_telegram_id=999,
    frentista_nome="Carlos Frentista",
    transaction_id="txn-abc123",
    campos_suspeitos=[
        {"campo": "bandeira",  "valor_lido": "???",   "confianca": 0.20},
        {"campo": "valor_brl", "valor_lido": "75.00", "confianca": 0.85},
    ],
    motivo="OCR_ILEGIVEL",
)
assert item.status == AuditStatus.PENDENTE_AUDITORIA
assert item.company_id == CID
assert "AUDITORIA" in item.mensagem_master
assert "Carlos Frentista" in item.mensagem_master
assert "resolver_auditoria" in item.mensagem_master
ok(f"Item criado: id={item.id} | motivo={item.motivo_escalonamento}")
ok(f"Preview:\n{item.mensagem_master[:250]}...")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 1B — Escalonamento: resolver pelo Master")
# ─────────────────────────────────────────────────────────────────────────────

resolvido = svc.resolver_auditoria(item.id, {"campo": "bandeira", "valor": "MASTERCARD"})
assert resolvido is not None
assert resolvido.status == AuditStatus.AUDITADO
assert resolvido.resolucao_master["valor"] == "MASTERCARD"
ok(f"Resolvido: {resolvido.status.value} | campo=bandeira → MASTERCARD")

pendentes = svc.listar_pendentes_auditoria(CID)
assert len(pendentes) == 0
ok("Zero auditorias pendentes após resolução ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 1C — Múltiplos itens pendentes")
# ─────────────────────────────────────────────────────────────────────────────

for i in range(3):
    svc.escalar_para_master(
        session_id=f"sess-00{i+2}",
        company_id=CID,
        frentista_telegram_id=999+i,
        frentista_nome=f"Frentista {i}",
        transaction_id=f"txn-{i:04d}",
        campos_suspeitos=[],
        motivo="DIVERGENCIA_CAIXA",
    )
pendentes = svc.listar_pendentes_auditoria(CID)
assert len(pendentes) == 3
ok(f"{len(pendentes)} itens pendentes de auditoria ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 2A — Post-it Digital: criar placeholder")
# ─────────────────────────────────────────────────────────────────────────────

p1 = svc.criar_postit("sess-001", CID, "bandeira",  "txn-abc123")
p2 = svc.criar_postit("sess-001", CID, "valor_brl", "txn-def456")
p3 = svc.criar_postit("sess-002", CID, "horario",   "txn-ghi789")

assert p1.label_erp == "VALOR_NAO_IDENTIFICADO"
assert not p1.resolvido
ok(f"Post-it criado: id={p1.id} | campo={p1.campo} | label={p1.label_erp}")
ok(f"Post-it criado: id={p2.id} | campo={p2.campo}")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 2B — Post-it: listar por sessão")
# ─────────────────────────────────────────────────────────────────────────────

lista = svc.listar_postits_sessao("sess-001", CID)
assert len(lista) == 2
ok(f"sess-001: {len(lista)} post-its pendentes ✓")
assert svc.tem_postits_pendentes("sess-001", CID) == True
ok("tem_postits_pendentes() == True ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 2C — Post-it: resolver")
# ─────────────────────────────────────────────────────────────────────────────

resultado = svc.resolver_postit(p1.id, "ELO DEBITO")
assert resultado is not None and resultado.resolvido
assert resultado.resolucao == "ELO DEBITO"
ok(f"Post-it {p1.id} resolvido: '{resultado.resolucao}'")

lista2 = svc.listar_postits_sessao("sess-001", CID)
assert len(lista2) == 1   # p2 ainda pendente
ok(f"Restam {len(lista2)} post-it(s) pendente(s) em sess-001 ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 3A — Sugestão Preditiva: alimentar histórico")
# ─────────────────────────────────────────────────────────────────────────────

# Wanderson: R$20 às 08h30 (toda semana)
for _ in range(4):
    svc.registrar_historico(CID, "Wanderson", "2.03.01.016", 20.0,
                            horario=time(8, 30), dia_semana=3)
# Moises: R$50 sem horário fixo
for _ in range(3):
    svc.registrar_historico(CID, "Moises", "2.02.02", 50.0, horario=None)

ok(f"Histórico alimentado: Wanderson (4×) + Moises (3×)")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 3B — Sugestão Preditiva: bater valor + horário")
# ─────────────────────────────────────────────────────────────────────────────

sug = svc.sugerir_colaborador(CID, valor=20.0, horario=time(8, 45))
assert sug is not None
assert sug.nome_colaborador == "Wanderson"
assert sug.conta_sugerida == "2.03.01.016"
assert sug.ocorrencias_historico >= 2
assert sug.confianca > 0.5
ok(f"{sug}")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 3C — Sugestão Preditiva: sem horário")
# ─────────────────────────────────────────────────────────────────────────────

sug2 = svc.sugerir_colaborador(CID, valor=50.0)
assert sug2 is not None
assert sug2.nome_colaborador == "Moises"
assert sug2.conta_sugerida == "2.02.02"
ok(f"{sug2}")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 3D — Sugestão Preditiva: abaixo do mínimo de hits")
# ─────────────────────────────────────────────────────────────────────────────

svc.registrar_historico(CID, "Leandro", "2.03.02.008", 80.0)  # só 1 hit
sug3 = svc.sugerir_colaborador(CID, valor=80.0)
assert sug3 is None  # 1 hit < PREDICTIVE_MIN_HITS=2
ok("Sem sugestão para 1 ocorrência (correto, abaixo do mínimo) ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 4A — Foto de Close: detectar campos borrados")
# ─────────────────────────────────────────────────────────────────────────────

campos_conf = {
    "bandeira":    0.20,   # borrado
    "valor_brl":   0.91,   # OK
    "horario":     0.30,   # borrado
    "autorizacao": 0.85,   # OK
}
borrados = svc.detectar_campo_borrado(campos_conf)
assert set(borrados) == {"bandeira", "horario"}
ok(f"Campos borrados detectados: {borrados} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 4B — Foto de Close: montar solicitação")
# ─────────────────────────────────────────────────────────────────────────────

req = svc.montar_solicitacao_closeup("bandeira", 0.20, "txn-abc")
assert "BANDEIRA" in req.mensagem_texto
assert "foto" in req.mensagem_audio.lower()
assert req.confianca_atual == 0.20
ok(f"Texto: {req.mensagem_texto[:80]}...")
ok(f"Áudio: {req.mensagem_audio}")

# ─────────────────────────────────────────────────────────────────────────────
sep("PROTOCOLO 4C — Foto de Close: avaliar todos os campos de uma vez")
# ─────────────────────────────────────────────────────────────────────────────

solicitacoes = svc.avaliar_necessidade_closeup(campos_conf, "txn-abc")
assert len(solicitacoes) == 2
campos_req = {s.campo for s in solicitacoes}
assert campos_req == {"bandeira", "horario"}
ok(f"{len(solicitacoes)} solicitações de close-up geradas: {campos_req} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("EXTRA — Explicação de divergência por áudio (texto TTS)")
# ─────────────────────────────────────────────────────────────────────────────

texto_tts = ContingencyService.explicar_divergencia_audio(
    nome_frentista="Ítalo",
    soma_prestado=545.0,
    total_vendas=500.0,
    diferenca=45.0,
)
assert "Ítalo" in texto_tts
assert "sobra" in texto_tts
assert "45" in texto_tts
ok(f"TTS divergência: '{texto_tts}'")

# ─────────────────────────────────────────────────────────────────────────────
sep("EXTRA — Resumo de pendências")
# ─────────────────────────────────────────────────────────────────────────────

resumo = svc.resumo_pendencias("sess-001", CID)
assert resumo["postits_pendentes"] == 1   # p2 ainda pendente
assert resumo["auditorias_pendentes"] == 0
assert resumo["pode_exportar"] == False   # ainda tem post-it
ok(f"Resumo sess-001: postits={resumo['postits_pendentes']} | auditorias={resumo['auditorias_pendentes']}")
ok(f"Pode exportar: {resumo['pode_exportar']} ✓")

svc.resolver_postit(p2.id, "150,00")
resumo2 = svc.resumo_pendencias("sess-001", CID)
assert resumo2["pode_exportar"] == True
ok("Após resolver último post-it → pode_exportar=True ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("✅ 12/12 TESTES PASSARAM — ContingencyService OK")
# ─────────────────────────────────────────────────────────────────────────────

print("""
  ┌────────────────────────────────────────────────────────────┐
  │         PROTOCOLO DE BLINDAGEM — LOGOS EYE ALFA            │
  ├────────────────────────────────────────────────────────────┤
  │  Protocolo 1 │ Escalonamento Master                        │
  │              │ [🚩 Auditoria Master] → PENDENTE_AUDITORIA  │
  │              │ /resolver_auditoria <id> campo=valor         │
  ├──────────────┼─────────────────────────────────────────────┤
  │  Protocolo 2 │ Post-it Digital                             │
  │              │ Campos ilegíveis → VALOR_NAO_IDENTIFICADO   │
  │              │ Fechamento não trava; Master resolve depois  │
  ├──────────────┼─────────────────────────────────────────────┤
  │  Protocolo 3 │ Sugestão Preditiva                          │
  │              │ valor + horário → histórico → sugere nome   │
  │              │ Mínimo 2 hits, tolerância ±R$2 / ±30min     │
  ├──────────────┼─────────────────────────────────────────────┤
  │  Protocolo 4 │ Foto de Close                               │
  │              │ conf < 35% → solicita close-up por áudio    │
  │              │ [📸 Enviar Foto de Close] no teclado inline  │
  ├──────────────┼─────────────────────────────────────────────┤
  │  Extra       │ [🔊 Explicar por Áudio]                     │
  │              │ TTS narra divergência ao frentista           │
  └────────────────────────────────────────────────────────────┘
""")
