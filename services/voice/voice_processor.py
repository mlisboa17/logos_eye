# services/voice/voice_processor.py
"""
VoiceProcessor — Pipeline completo de Speech-to-Text para o Logos Eye.

Fluxo:
  Telegram (.ogg) → download bytes → pydub/ffmpeg converte para .wav
  → Whisper transcreve → texto limpo → IntentParser extrai intenção

Modelos Whisper disponíveis (local):
  - "base"  : ~74MB,  ~1–2s por áudio curto  ← padrão operacional
  - "small" : ~244MB, ~3–5s, melhor sotaque nordestino/PE

Para modo produção com placa GPU: definir USE_GPU=True no .env
Para fallback via API OpenAI (sem GPU): definir WHISPER_USE_API=True
"""
from __future__ import annotations
import io
import os
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


# ─── Enums ────────────────────────────────────────────────────────────────────

class WhisperBackend(str, Enum):
    LOCAL = "local"    # openai-whisper rodando localmente
    API   = "api"      # OpenAI Whisper API (fallback pago)


# ─── Resultado da Transcrição ─────────────────────────────────────────────────

@dataclass
class TranscricaoResultado:
    texto: str                        # transcrição limpa
    texto_raw: str                    # saída bruta do Whisper
    idioma_detectado: str             # "pt", "en", etc.
    confianca: float                  # 0–1 (estimada pelo avg_logprob)
    duracao_audio_s: float
    tempo_processamento_s: float
    backend_usado: WhisperBackend
    session_id: Optional[str] = None
    frentista_telegram_id: Optional[int] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)

    @property
    def texto_display(self) -> str:
        return self.texto.strip().capitalize()

    def para_log_auditoria(self) -> dict:
        return {
            "texto_transcrito": self.texto,
            "idioma": self.idioma_detectado,
            "confianca": round(self.confianca, 3),
            "backend": self.backend_usado.value,
            "duracao_audio_s": round(self.duracao_audio_s, 2),
            "tempo_processamento_s": round(self.tempo_processamento_s, 2),
            "timestamp": self.timestamp.isoformat(),
            "session_id": self.session_id,
            "frentista_id": self.frentista_telegram_id,
        }


# ─── VoiceProcessor ──────────────────────────────────────────────────────────

class VoiceProcessor:
    """
    Gerencia todo o ciclo de vida do áudio vindo do Telegram.

    Uso:
        processor = VoiceProcessor()
        resultado = await processor.processar(ogg_bytes, session_id=..., frentista_id=...)
        print(resultado.texto)
    """

    def __init__(
        self,
        modelo: str = "base",             # "base" | "small" | "medium"
        backend: WhisperBackend = WhisperBackend.LOCAL,
        idioma: str = "pt",               # força PT para evitar confusão com ES
        temp_dir: Optional[str] = None,
    ) -> None:
        self.modelo_nome = modelo
        self.backend = backend
        self.idioma = idioma
        self.temp_dir = temp_dir or tempfile.gettempdir()
        self._whisper_model = None        # lazy init — carrega só na 1ª chamada
        logger.info(
            "[VoiceProcessor] Inicializado: modelo=%s backend=%s idioma=%s",
            modelo, backend.value, idioma,
        )

    # ── Inicialização lazy do modelo Whisper ──────────────────────────────────

    def _get_model(self):
        if self._whisper_model is None:
            import whisper  # type: ignore
            logger.info("[VoiceProcessor] Carregando modelo Whisper '%s'...", self.modelo_nome)
            t0 = time.perf_counter()
            self._whisper_model = whisper.load_model(self.modelo_nome)
            logger.info(
                "[VoiceProcessor] Modelo carregado em %.1fs",
                time.perf_counter() - t0,
            )
        return self._whisper_model

    # ── Conversão OGG → WAV ───────────────────────────────────────────────────

    @staticmethod
    def ogg_para_wav(ogg_bytes: bytes, saida_path: str) -> float:
        """
        Converte bytes .ogg (Telegram voice) para .wav via pydub+ffmpeg.
        Retorna duração em segundos.
        """
        try:
            from pydub import AudioSegment  # type: ignore
            audio = AudioSegment.from_ogg(io.BytesIO(ogg_bytes))
            # Normaliza: 16kHz mono (padrão Whisper)
            audio = audio.set_frame_rate(16000).set_channels(1)
            audio.export(saida_path, format="wav")
            return len(audio) / 1000.0  # ms → s
        except Exception as e:
            logger.error("[VoiceProcessor] Erro na conversão OGG→WAV: %s", e)
            # Fallback: tenta ffmpeg direto via subprocess
            return VoiceProcessor._ogg_para_wav_ffmpeg(ogg_bytes, saida_path)

    @staticmethod
    def _ogg_para_wav_ffmpeg(ogg_bytes: bytes, saida_path: str) -> float:
        """Fallback usando ffmpeg subprocess se pydub falhar."""
        import subprocess
        ogg_tmp = saida_path.replace(".wav", "_input.ogg")
        Path(ogg_tmp).write_bytes(ogg_bytes)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", ogg_tmp,
                "-ar", "16000", "-ac", "1",
                saida_path,
            ],
            check=True,
            capture_output=True,
        )
        Path(ogg_tmp).unlink(missing_ok=True)
        # Duração via ffprobe
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", saida_path],
                capture_output=True, text=True,
            )
            return float(result.stdout.strip())
        except Exception:
            return 0.0

    # ── Transcrição Local (Whisper) ───────────────────────────────────────────

    def _transcrever_local(self, wav_path: str) -> tuple[str, str, float]:
        """
        Retorna (texto_limpo, idioma_detectado, confianca_estimada).
        """
        model = self._get_model()
        result = model.transcribe(
            wav_path,
            language=self.idioma,
            fp16=False,         # False = CPU safe
            verbose=False,
        )
        texto_raw = result.get("text", "").strip()

        # Estima confiança pela média dos log-probs dos segmentos
        segmentos = result.get("segments", [])
        if segmentos:
            avg_logprob = sum(s.get("avg_logprob", -1.0) for s in segmentos) / len(segmentos)
            # Converte log-prob (tipicamente -2.0 a 0.0) para escala 0–1
            confianca = max(0.0, min(1.0, (avg_logprob + 2.0) / 2.0))
        else:
            confianca = 0.5

        idioma = result.get("language", self.idioma)
        return texto_raw, idioma, confianca

    # ── Transcrição via API OpenAI ────────────────────────────────────────────

    @staticmethod
    def _transcrever_api(wav_path: str, api_key: str) -> tuple[str, str, float]:
        """Fallback pago via OpenAI Whisper API."""
        import openai  # type: ignore
        client = openai.OpenAI(api_key=api_key)
        with open(wav_path, "rb") as f:
            result = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                language="pt",
                response_format="verbose_json",
            )
        return result.text.strip(), "pt", 0.85  # API não devolve confiança

    # ── Método principal ──────────────────────────────────────────────────────

    async def processar(
        self,
        ogg_bytes: bytes,
        session_id: Optional[str] = None,
        frentista_telegram_id: Optional[int] = None,
    ) -> TranscricaoResultado:
        """
        Processa bytes .ogg do Telegram e retorna TranscricaoResultado.

        Lança VoiceProcessorError em caso de falha irrecuperável.
        """
        t_inicio = time.perf_counter()

        # Cria arquivos temporários
        wav_path = os.path.join(self.temp_dir, f"logos_voice_{session_id or 'tmp'}.wav")

        try:
            # 1. Converte OGG → WAV
            duracao = self.ogg_para_wav(ogg_bytes, wav_path)
            logger.info(
                "[VoiceProcessor] Áudio convertido: %.1fs | session=%s",
                duracao, session_id,
            )

            # 2. Transcreve
            if self.backend == WhisperBackend.API:
                api_key = getattr(settings, "OPENAI_API_KEY", None)
                if not api_key:
                    raise VoiceProcessorError("OPENAI_API_KEY não configurada para backend API.")
                texto_raw, idioma, confianca = self._transcrever_api(wav_path, api_key)
            else:
                texto_raw, idioma, confianca = self._transcrever_local(wav_path)

            texto_limpo = _limpar_transcricao(texto_raw)
            tempo = time.perf_counter() - t_inicio

            resultado = TranscricaoResultado(
                texto=texto_limpo,
                texto_raw=texto_raw,
                idioma_detectado=idioma,
                confianca=confianca,
                duracao_audio_s=duracao,
                tempo_processamento_s=tempo,
                backend_usado=self.backend,
                session_id=session_id,
                frentista_telegram_id=frentista_telegram_id,
            )

            logger.info(
                "[VoiceProcessor] ✅ Transcrição: '%s' (conf=%.0f%%) em %.1fs",
                texto_limpo[:60], confianca * 100, tempo,
            )
            return resultado

        except VoiceProcessorError:
            raise
        except Exception as e:
            logger.error("[VoiceProcessor] Erro inesperado: %s", e, exc_info=True)
            raise VoiceProcessorError(f"Falha no processamento de voz: {e}") from e
        finally:
            # Limpeza de arquivos temporários
            for path in [wav_path]:
                try:
                    Path(path).unlink(missing_ok=True)
                except Exception:
                    pass


# ─── Utilitários ──────────────────────────────────────────────────────────────

def _limpar_transcricao(texto: str) -> str:
    """
    Remove artefatos comuns do Whisper em áudios curtos:
    - '[MUSIC]', '[SOUND]', repetições, pontuação estranha
    """
    import re
    # Remove tags entre colchetes
    texto = re.sub(r"\[.*?\]", "", texto)
    # Remove repetições consecutivas de palavras
    texto = re.sub(r"\b(\w+)( \1\b)+", r"\1", texto, flags=re.I)
    # Normaliza espaços
    texto = " ".join(texto.split())
    return texto.strip()


# ─── Exceção ──────────────────────────────────────────────────────────────────

class VoiceProcessorError(Exception):
    """Erro irrecuperável no pipeline de voz."""
    pass
