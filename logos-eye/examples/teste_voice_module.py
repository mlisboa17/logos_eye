#!/usr/bin/env python3
"""
Teste standalone: Módulo de Voz completo (sem dependências externas).
Cobre IntentParser, GoldHintProcessor, VozTemplate, ExtractionPatch.
Roda diretamente: python3 teste_voice_module.py
"""
import sys
import os
from unittest.mock import MagicMock

# ── Mocks ────────────────────────────────────────────────────────────────────
sys.modules["pydantic_settings"] = MagicMock()
sys.modules["pydantic"] = MagicMock()
sys.modules["core"] = MagicMock()
sys.modules["core.config"] = MagicMock(settings=MagicMock(
    MODO_CALIBRACAO=True,
    MASTER_TELEGRAM_ID=123456789,
    CALIBRACAO_META_TRANSACOES=150,
))
sys.modules["core.logging"] = MagicMock()
sys.modules["core.logging"].get_logger = lambda name: MagicMock()

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.voice.intent_parser import (
    IntentParser, TipoIntencao, EntidadesVoz
)
from services.voice.gold_hint import GoldHintProcessor, ExtractionPatch
from services.voice.tts_service import VozTemplate
from services.voice.voice_processor import _limpar_transcricao

def sep(t): print(f"\n{'─'*58}\n  {t}\n{'─'*58}")
def ok(m):  print(f"  ✅  {m}")
def fail(m): print(f"  ❌  {m}"); sys.exit(1)

parser = IntentParser()

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 1 — Comando: CONFIRMAR")
# ─────────────────────────────────────────────────────────────────────────────

casos_confirmar = [
    "confirmar lançamento",
    "Confirma",
    "tá confirmado",
    "pode confirmar",
]
for texto in casos_confirmar:
    r = parser.parse(texto)
    assert r.tipo == TipoIntencao.CONFIRMAR, f"'{texto}': esperado CONFIRMAR, got {r.tipo}"
    assert r.acao_imediata == True
    ok(f"'{texto}' → {r.tipo.value} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 2 — Comando: MUDAR BANDEIRA")
# ─────────────────────────────────────────────────────────────────────────────

casos_bandeira = [
    ("mudar para Elo Débito",        "ELO DÉBITO",          "036"),
    ("trocar para Mastercard",       "MASTERCARD",          "033"),
    ("mudar para Premmia Crédito",   "PREMMIA CRÉDITO",     "022"),
    ("troca para PIX",               "PIX",                 "014"),
    ("mudar para Visa Electron",     "VISA ELECTRON",       "031"),
]
for texto, bandeira_esp, ref_esp in casos_bandeira:
    r = parser.parse(texto)
    assert r.tipo == TipoIntencao.MUDAR_BANDEIRA, f"'{texto}': esperado MUDAR_BANDEIRA, got {r.tipo}"
    assert r.entidades.bandeiras, f"'{texto}': sem bandeiras extraídas"
    assert r.entidades.bandeiras[0] == bandeira_esp, \
        f"'{texto}': bandeira '{r.entidades.bandeiras[0]}' != '{bandeira_esp}'"
    assert r.entidades.codigo_gateway == ref_esp, \
        f"'{texto}': ref '{r.entidades.codigo_gateway}' != '{ref_esp}'"
    ok(f"'{texto}' → {r.entidades.bandeiras[0]} (Ref {ref_esp}) ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 3 — Comando: LANÇAR COMO VALE")
# ─────────────────────────────────────────────────────────────────────────────

for texto in ["lançar como vale", "lança como vale", "isso é como vale"]:
    r = parser.parse(texto)
    assert r.tipo == TipoIntencao.LANCAR_COMO_VALE, f"'{texto}': got {r.tipo}"
    ok(f"'{texto}' → {r.tipo.value} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 4 — Contexto: PESSOA + CONTA (Dica de Ouro)")
# ─────────────────────────────────────────────────────────────────────────────

casos_pessoa = [
    ("essa nota de 50 é do Sr. Moises",   "Moises",     "2.02.02",          [50.0]),
    ("Wanderson abastecimento 20 reais",  "Wanderson",  "2.03.01.016",      [20.0]),
    ("jeymerson hora extra",              "Jeymerson",  "2.03.02.008",      []),
    ("folguista 150,00 reais",            "Folguista",  "2.03.02.023",      [150.0]),
    ("lacre SA manutenção",               "Lacre SA",   "2.03.01.002.002",  []),
    ("leandro 80 reais",                  "Leandro",    "2.03.02.008",      [80.0]),
]
for texto, pessoa_esp, conta_esp, valores_esp in casos_pessoa:
    r = parser.parse(texto)
    assert r.tipo == TipoIntencao.CONTEXTO_PESSOA, \
        f"'{texto}': esperado CONTEXTO_PESSOA, got {r.tipo}"
    assert r.entidades.pessoas, f"'{texto}': sem pessoas"
    assert r.entidades.pessoas[0] == pessoa_esp, \
        f"'{texto}': pessoa '{r.entidades.pessoas[0]}' != '{pessoa_esp}'"
    assert r.entidades.conta_sugerida == conta_esp, \
        f"'{texto}': conta '{r.entidades.conta_sugerida}' != '{conta_esp}'"
    if valores_esp:
        assert r.entidades.valores_brl == valores_esp, \
            f"'{texto}': valores {r.entidades.valores_brl} != {valores_esp}"
    ok(f"'{texto}' → {pessoa_esp} | conta={conta_esp} | R$={r.entidades.valores_brl} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 5 — Contexto: BANDEIRA sem comando 'mudar para'")
# ─────────────────────────────────────────────────────────────────────────────

r = parser.parse("esse cartão aqui é Premmia Débito")
assert r.tipo == TipoIntencao.CONTEXTO_BANDEIRA
assert r.entidades.bandeiras[0] == "PREMMIA DÉBITO"
assert r.entidades.codigo_gateway == "027"
ok(f"Contexto bandeira → {r.entidades.bandeiras[0]} (Ref 027) ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 6 — Valores monetários")
# ─────────────────────────────────────────────────────────────────────────────

casos_valor = [
    ("R$ 150,00",       [150.0]),
    ("50 reais",        [50.0]),
    ("R$ 1500",         [1500.0]),
    ("cinquenta reais", [50.0]),
    ("cem reais",       [100.0]),
]
for texto, esperado in casos_valor:
    r = parser.parse(texto)
    assert r.entidades.valores_brl == esperado, \
        f"'{texto}': {r.entidades.valores_brl} != {esperado}"
    ok(f"'{texto}' → R$ {esperado} ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 7 — GoldHintProcessor: registrar + consumir")
# ─────────────────────────────────────────────────────────────────────────────

proc = GoldHintProcessor()

# Registra hint de pessoa
hint = proc.registrar_transcricao(
    session_id="sess-001",
    frentista_telegram_id=999,
    texto_transcrito="essa nota de 50 reais é do Sr. Moises",
)
assert hint is not None
assert hint.pessoa == "Moises"
assert hint.conta_sugerida == "2.02.02"
assert hint.valores_brl == [50.0]
assert hint.valido == True
ok(f"Hint registrado: {hint}")

# Obtém patch (consome o hint)
patch = proc.obter_patch("sess-001")
assert patch is not None
assert patch.campo_conta == "2.02.02"
assert patch.campo_valor_hint == 50.0
assert patch.tem_patch() == True
ok(f"Patch obtido: conta={patch.campo_conta} | valor_hint={patch.campo_valor_hint}")

# Segunda chamada: hint já foi consumido
patch2 = proc.obter_patch("sess-001")
assert patch2 is None
ok("Hint consumido (use-once): próxima chamada retorna None ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 8 — ExtractionPatch.aplicar() sobre campos OCR")
# ─────────────────────────────────────────────────────────────────────────────

# Simula campos do OCR com baixa confiança
campos_ocr = {
    "codigo_conta": ("2.02.02",  0.55),   # OCR leu certo mas com baixa confiança
    "total_vendas": ("1200.00",  0.90),
    "responsavel":  ("Carlos",   0.85),
}

patch_ativo = ExtractionPatch(
    campo_conta="2.02.02",
    campo_valor_hint=50.0,
    boost_confianca=0.20,
)

campos_patchados = patch_ativo.aplicar(campos_ocr)

# conta_sugerida casa → deve ter boost
_, conf_conta = campos_patchados["codigo_conta"]
assert conf_conta == 0.75, f"Esperado 0.75, got {conf_conta}"
ok(f"Conta 2.02.02: 55% → {conf_conta:.0%} com boost ✓")

# total_vendas e responsavel não casam → sem alteração
_, conf_tv = campos_patchados["total_vendas"]
assert conf_tv == 0.90
ok(f"total_vendas: mantido 90% ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 9 — GoldHint: comandos diretos NÃO viram hint")
# ─────────────────────────────────────────────────────────────────────────────

proc2 = GoldHintProcessor()
hint_nulo = proc2.registrar_transcricao(
    session_id="sess-002",
    frentista_telegram_id=999,
    texto_transcrito="confirmar lançamento",  # comando direto
)
assert hint_nulo is None
ok("Comando 'confirmar lançamento' não vira hint (correto) ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 10 — VozTemplate: mensagens TTS")
# ─────────────────────────────────────────────────────────────────────────────

tpl = VozTemplate()

msg1 = VozTemplate.alerta_divergencia("Ítalo", 15.0, sobra=True)
assert "Márcio" in msg1 and "Ítalo" in msg1 and "15,00" in msg1
ok(f"alerta_divergencia: '{msg1}'")

msg2 = VozTemplate.alerta_divergencia("Carlos", 30.0, sobra=False)
assert "falta" in msg2 and "30,00" in msg2
ok(f"alerta_divergencia (falta): '{msg2}'")

msg3 = VozTemplate.confirmacao_lancamento("PREMMIA CRÉDITO", 150.0)
assert "PREMMIA" in msg3 and "150,00" in msg3
ok(f"confirmacao_lancamento: '{msg3}'")

msg4 = VozTemplate.duvida_bandeira(78.50)
assert "78,50" in msg4
ok(f"duvida_bandeira: '{msg4}'")

msg5 = VozTemplate.meta_calibracao_atingida(150)
assert "150" in msg5
ok(f"meta_calibracao_atingida: '{msg5}'")

msg6 = VozTemplate.erro_divergencia_critica("Pedro", 45.0)
assert "Pedro" in msg6 and "45,00" in msg6
ok(f"erro_divergencia_critica: '{msg6}'")

# ─────────────────────────────────────────────────────────────────────────────
sep("TESTE 11 — _limpar_transcricao(): artefatos Whisper")
# ─────────────────────────────────────────────────────────────────────────────

casos_limpeza = [
    ("[MUSIC] confirmar lançamento [SOUND]",   "confirmar lançamento"),
    ("confirmar confirmar confirmar",          "confirmar"),
    ("  texto   com   espaços   extras  ",     "texto com espaços extras"),
    ("[Ruído de fundo] Moises 50 reais",        "Moises 50 reais"),
]
for entrada, esperado in casos_limpeza:
    saida = _limpar_transcricao(entrada)
    assert saida == esperado, f"'{entrada}' → '{saida}' (esperado: '{esperado}')"
    ok(f"'{entrada[:40]}' → '{saida}' ✓")

# ─────────────────────────────────────────────────────────────────────────────
sep("✅ TODOS OS 11 TESTES PASSARAM — Módulo de Voz OK")
# ─────────────────────────────────────────────────────────────────────────────

print("""
  Arquitetura do módulo de voz:
  ┌─────────────────────────────────────────────────────────┐
  │  Telegram .ogg bytes                                    │
  │        ↓                                                │
  │  VoiceProcessor: OGG → WAV (pydub/ffmpeg)               │
  │        ↓                                                │
  │  Whisper (local 'base') → TranscricaoResultado          │
  │        ↓                                                │
  │  IntentParser → ResultadoIntencao                       │
  │        ↓                                                │
  │  ┌─────────────────┐   ┌───────────────────────────┐   │
  │  │  Comando direto │   │  Contexto (Dica de Ouro)  │   │
  │  │  ─────────────  │   │  ─────────────────────    │   │
  │  │  CONFIRMAR      │   │  GoldHintProcessor        │   │
  │  │  MUDAR_BANDEIRA │   │  → ExtractionPatch        │   │
  │  │  LANCAR_VALE    │   │  → ExtractionService      │   │
  │  │  CORRIGIR_VALOR │   └───────────────────────────┘   │
  │  │  EXPORTAR       │                                    │
  │  └─────────────────┘                                    │
  │        ↓                                                │
  │  TTSService: resposta audível PT-BR                     │
  │  (edge-tts → gtts → pyttsx3)                           │
  └─────────────────────────────────────────────────────────┘
""")
