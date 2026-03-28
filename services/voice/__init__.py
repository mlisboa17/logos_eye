# services/voice/__init__.py
from services.voice.voice_processor import VoiceProcessor, TranscricaoResultado, VoiceProcessorError
from services.voice.intent_parser import IntentParser, ResultadoIntencao, TipoIntencao
from services.voice.tts_service import TTSService, TTSResultado, VozTemplate
from services.voice.gold_hint import GoldHintProcessor, GoldHint, ExtractionPatch, gold_hint_processor

__all__ = [
    "VoiceProcessor", "TranscricaoResultado", "VoiceProcessorError",
    "IntentParser", "ResultadoIntencao", "TipoIntencao",
    "TTSService", "TTSResultado", "VozTemplate",
    "GoldHintProcessor", "GoldHint", "ExtractionPatch", "gold_hint_processor",
]
