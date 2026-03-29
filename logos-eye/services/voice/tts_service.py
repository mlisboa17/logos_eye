# services/voice/tts_service.py
"""
TTSService — Text-to-Speech em Português do Brasil para o Logos Eye.

Backends disponíveis (em ordem de preferência):
  1. edge-tts  : Microsoft Edge TTS, voz "pt-BR-FranciscaNeural" — melhor qualidade, requer internet
  2. gTTS      : Google TTS, voz "pt" BR — fallback online simples
  3. pyttsx3   : TTS offline via SAPI/espeak — fallback sem internet

Casos de uso:
  - Alertas de voz ao Master em MODO_CALIBRACAO
  - Confirmações audíveis para frentista (acessibilidade)
  - Mensagens de divergência crítica

Templates de voz pré-definidos para o ecossistema Logos:
  - alerta_divergencia(nome, valor)  → "Márcio, o caixa do {nome} está com sobra de {valor}..."
  - confirmacao_lancamento(bandeira) → "Lançamento de {bandeira} confirmado."
  - duvida_bandeira(campo)           → "Qual a bandeira do cartão de {valor} reais?"
"""
from __future__ import annotations
import io
import os
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

from core.logging import get_logger

logger = get_logger(__name__)


# ─── Backend ──────────────────────────────────────────────────────────────────

class TTSBackend(str, Enum):
    EDGE_TTS = "edge_tts"
    GTTS     = "gtts"
    PYTTSX3  = "pyttsx3"


# ─── Resultado ────────────────────────────────────────────────────────────────

@dataclass
class TTSResultado:
    audio_bytes: bytes       # MP3 ou WAV
    formato: str             # "mp3" | "wav"
    texto: str
    backend_usado: TTSBackend
    duracao_estimada_s: float  # ~150 palavras/min para PT-BR


# ─── Templates de voz do ecossistema ─────────────────────────────────────────

class VozTemplate:
    """Templates de texto TTS para os cenários do Logos Eye."""

    @staticmethod
    def alerta_divergencia(nome_frentista: str, diferenca: float, sobra: bool = True) -> str:
        tipo = "sobra" if sobra else "falta"
        valor_str = f"{diferenca:.2f}".replace(".", ",")
        return (
            f"Márcio, o caixa do {nome_frentista} está com {tipo} de "
            f"{valor_str} reais. O que devo fazer?"
        )

    @staticmethod
    def confirmacao_lancamento(bandeira: str, valor: Optional[float] = None) -> str:
        if valor:
            valor_str = f"{valor:.2f}".replace(".", ",")
            return f"Lançamento de {bandeira}, {valor_str} reais, confirmado com sucesso."
        return f"Lançamento de {bandeira} confirmado."

    @staticmethod
    def duvida_bandeira(valor: float) -> str:
        valor_str = f"{valor:.2f}".replace(".", ",")
        return f"Qual é a bandeira do cartão de {valor_str} reais?"

    @staticmethod
    def duvida_campo(campo: str, valor_detectado: str) -> str:
        return (
            f"Não tenho certeza sobre o campo {campo}. "
            f"O sistema leu {valor_detectado}. Está correto?"
        )

    @staticmethod
    def sessao_exportada(total_cartoes: float) -> str:
        total_str = f"{total_cartoes:.2f}".replace(".", ",")
        return f"Fechamento exportado. Total em cartões: {total_str} reais."

    @staticmethod
    def meta_calibracao_atingida(total: int) -> str:
        return (
            f"Parabéns Márcio! Meta de calibração atingida com {total} transações validadas. "
            f"O Logos Eye está pronto para operar de forma autônoma."
        )

    @staticmethod
    def erro_divergencia_critica(nome: str, diferenca: float) -> str:
        valor_str = f"{diferenca:.2f}".replace(".", ",")
        return (
            f"Atenção! Divergência crítica no caixa do {nome}: "
            f"{valor_str} reais de diferença. Intervenção necessária."
        )


# ─── TTSService ───────────────────────────────────────────────────────────────

class TTSService:
    """
    Converte texto em áudio MP3/WAV em PT-BR.

    Uso:
        tts = TTSService()
        resultado = await tts.sintetizar("Márcio, sobra de 15 reais.")
        # resultado.audio_bytes → enviar via bot.send_voice(...)
    """

    def __init__(
        self,
        backend: TTSBackend = TTSBackend.EDGE_TTS,
        voz_edge: str = "pt-BR-FranciscaNeural",
        velocidade_edge: str = "+0%",
        temp_dir: Optional[str] = None,
    ) -> None:
        self.backend = backend
        self.voz_edge = voz_edge
        self.velocidade_edge = velocidade_edge
        self.temp_dir = temp_dir or tempfile.gettempdir()
        logger.info("[TTS] Inicializado: backend=%s voz=%s", backend.value, voz_edge)

    # ── Edge-TTS (melhor qualidade) ───────────────────────────────────────────

    async def _sintetizar_edge(self, texto: str) -> bytes:
        """Microsoft Edge TTS — neuronal PT-BR, voz feminina clara."""
        import edge_tts  # type: ignore
        communicate = edge_tts.Communicate(
            text=texto,
            voice=self.voz_edge,
            rate=self.velocidade_edge,
        )
        buf = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        return buf.getvalue()

    # ── gTTS (fallback online) ────────────────────────────────────────────────

    @staticmethod
    def _sintetizar_gtts(texto: str) -> bytes:
        """Google TTS — simples, sem neuronal, mas confiável."""
        from gtts import gTTS  # type: ignore
        tts = gTTS(text=texto, lang="pt", slow=False)
        buf = io.BytesIO()
        tts.write_to_fp(buf)
        return buf.getvalue()

    # ── pyttsx3 (fallback offline) ────────────────────────────────────────────

    def _sintetizar_pyttsx3(self, texto: str) -> bytes:
        """TTS offline via espeak/SAPI — sem dependência de rede."""
        import pyttsx3  # type: ignore
        engine = pyttsx3.init()
        # Tenta selecionar voz PT-BR se disponível
        voices = engine.getProperty("voices")
        for v in voices:
            if "brazil" in v.name.lower() or "pt_br" in v.id.lower() or "portuguese" in v.name.lower():
                engine.setProperty("voice", v.id)
                break
        engine.setProperty("rate", 160)  # palavras/min

        wav_path = os.path.join(self.temp_dir, "logos_tts_tmp.wav")
        engine.save_to_file(texto, wav_path)
        engine.runAndWait()

        data = Path(wav_path).read_bytes()
        Path(wav_path).unlink(missing_ok=True)
        return data

    # ── Método principal ──────────────────────────────────────────────────────

    async def sintetizar(
        self,
        texto: str,
        backend_override: Optional[TTSBackend] = None,
    ) -> TTSResultado:
        """
        Converte texto em áudio. Tenta o backend principal e faz fallback
        automático em caso de erro.

        Returns TTSResultado com os bytes do áudio.
        """
        backend = backend_override or self.backend
        backends_tentados = []

        # Sequência de fallback: edge_tts → gtts → pyttsx3
        ordem = [backend]
        for b in TTSBackend:
            if b not in ordem:
                ordem.append(b)

        ultimo_erro = None
        for b in ordem:
            backends_tentados.append(b)
            try:
                if b == TTSBackend.EDGE_TTS:
                    audio_bytes = await self._sintetizar_edge(texto)
                    fmt = "mp3"
                elif b == TTSBackend.GTTS:
                    audio_bytes = self._sintetizar_gtts(texto)
                    fmt = "mp3"
                else:
                    audio_bytes = self._sintetizar_pyttsx3(texto)
                    fmt = "wav"

                palavras = len(texto.split())
                duracao = palavras / 2.5  # ~2.5 palavras/seg para TTS

                logger.info(
                    "[TTS] ✅ Áudio gerado: %d bytes | backend=%s | texto='%s...'",
                    len(audio_bytes), b.value, texto[:40],
                )
                return TTSResultado(
                    audio_bytes=audio_bytes,
                    formato=fmt,
                    texto=texto,
                    backend_usado=b,
                    duracao_estimada_s=duracao,
                )
            except Exception as e:
                ultimo_erro = e
                logger.warning("[TTS] Backend %s falhou: %s — tentando próximo...", b.value, e)

        raise TTSError(f"Todos os backends TTS falharam. Último erro: {ultimo_erro}")

    # ── Atalhos para templates ────────────────────────────────────────────────

    async def alerta_divergencia_master(
        self, nome_frentista: str, diferenca: float, sobra: bool = True
    ) -> TTSResultado:
        texto = VozTemplate.alerta_divergencia(nome_frentista, diferenca, sobra)
        return await self.sintetizar(texto)

    async def confirmar_lancamento(
        self, bandeira: str, valor: Optional[float] = None
    ) -> TTSResultado:
        texto = VozTemplate.confirmacao_lancamento(bandeira, valor)
        return await self.sintetizar(texto)

    async def perguntar_bandeira(self, valor: float) -> TTSResultado:
        texto = VozTemplate.duvida_bandeira(valor)
        return await self.sintetizar(texto)


# ─── Exceção ──────────────────────────────────────────────────────────────────

class TTSError(Exception):
    pass
