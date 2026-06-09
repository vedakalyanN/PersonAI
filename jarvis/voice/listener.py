"""
Voice Listener — Phase 2
STT pipeline:
  Wake word detection (Porcupine or keyword fallback)
  → Voice Activity Detection (webrtcvad)
  → Whisper transcription (local, free)
  → Text stream to Mother Agent

Falls back gracefully to text input if audio hardware unavailable.
"""

import asyncio
import os
import io
import queue
import threading
import struct
import time
from pathlib import Path


class WakeWordDetector:
    """
    Wake word detection — 'Hey Jarvis'.
    Uses Porcupine if API key available, else simple keyword match on transcript.
    """
    WAKE_PHRASES = ["hey jarvis", "jarvis", "okay jarvis", "yo jarvis"]

    def __init__(self):
        self._porcupine = self._init_porcupine()

    def _init_porcupine(self):
        key = os.environ.get("PORCUPINE_API_KEY")
        if not key:
            return None
        try:
            import pvporcupine
            return pvporcupine.create(
                access_key=key,
                keywords=["jarvis"],
            )
        except Exception:
            return None

    def is_wake_phrase(self, text: str) -> bool:
        """Check if text contains wake phrase (text-mode fallback)."""
        return any(p in text.lower() for p in self.WAKE_PHRASES)

    def strip_wake_phrase(self, text: str) -> str:
        """Remove wake phrase from utterance."""
        for p in self.WAKE_PHRASES:
            text = text.lower().replace(p, "").strip(" ,.")
        return text.strip()

    @property
    def has_hardware(self) -> bool:
        return self._porcupine is not None


class WhisperSTT:
    """
    Local Whisper transcription — free, private, runs on-device.
    Falls back to SpeechRecognition (Google) if Whisper not installed.
    """

    def __init__(self):
        self._model = self._load_whisper()
        self._sr_recognizer = self._load_sr()

    def _load_whisper(self):
        try:
            import whisper
            print("[voice] Loading Whisper (tiny model — fast + local)...")
            return whisper.load_model("tiny")
        except ImportError:
            return None

    def _load_sr(self):
        try:
            import speech_recognition as sr
            return sr.Recognizer()
        except ImportError:
            return None

    def transcribe_file(self, audio_path: str) -> str:
        """Transcribe audio file using Whisper."""
        if self._model:
            result = self._model.transcribe(audio_path)
            return result["text"].strip()
        return ""

    def transcribe_audio(self, audio_data) -> str:
        """Transcribe audio data using SpeechRecognition fallback."""
        if not self._sr_recognizer:
            return ""
        try:
            import speech_recognition as sr
            return self._sr_recognizer.recognize_google(audio_data)
        except Exception:
            return ""

    @property
    def available(self) -> bool:
        return self._model is not None or self._sr_recognizer is not None


class MicrophoneStream:
    """
    Microphone input with Voice Activity Detection.
    Captures speech segments, ignores silence.
    """
    RATE       = 16000
    CHUNK      = 480   # 30ms at 16kHz — VAD requirement
    SILENCE_MS = 800   # ms of silence = end of utterance

    def __init__(self):
        self._audio_queue: queue.Queue = queue.Queue()
        self._running = False
        self._available = self._check_hardware()

    def _check_hardware(self) -> bool:
        try:
            import pyaudio
            pa = pyaudio.PyAudio()
            pa.terminate()
            return True
        except Exception:
            return False

    def _vad_is_speech(self, chunk: bytes) -> bool:
        """Voice Activity Detection via webrtcvad."""
        try:
            import webrtcvad
            vad = webrtcvad.Vad(2)  # aggressiveness 0-3
            return vad.is_speech(chunk, self.RATE)
        except Exception:
            return True  # assume speech if VAD unavailable

    def capture_utterance(self, timeout: float = 10.0) -> bytes:
        """
        Record until silence detected.
        Returns raw PCM audio bytes.
        """
        if not self._available:
            return b""

        try:
            import pyaudio
            pa     = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self.RATE,
                input=True,
                frames_per_buffer=self.CHUNK,
            )

            frames        = []
            silent_chunks = 0
            speaking      = False
            max_silent    = int(self.SILENCE_MS / 30)  # chunks of 30ms

            start = time.time()
            while time.time() - start < timeout:
                chunk = stream.read(self.CHUNK, exception_on_overflow=False)
                is_speech = self._vad_is_speech(chunk)

                if is_speech:
                    speaking = True
                    silent_chunks = 0
                    frames.append(chunk)
                elif speaking:
                    silent_chunks += 1
                    frames.append(chunk)
                    if silent_chunks > max_silent:
                        break  # end of utterance

            stream.stop_stream()
            stream.close()
            pa.terminate()

            return b"".join(frames) if speaking else b""

        except Exception:
            return b""

    @property
    def available(self) -> bool:
        return self._available


class VoiceListener:
    """
    Full voice pipeline:
      Wake word → VAD → Whisper STT → text stream

    Modes:
      ACTIVE:    wake word triggered, listening
      PASSIVE:   always-on ambient (desktop only)
      TEXT:      fallback for no hardware
    """

    def __init__(self):
        self.wake    = WakeWordDetector()
        self.stt     = WhisperSTT()
        self.mic     = MicrophoneStream()
        self._mode   = self._detect_mode()
        print(f"[voice] Mode: {self._mode} | Whisper: {self.stt.available} | Mic: {self.mic.available}")

    def _detect_mode(self) -> str:
        if self.mic.available and self.stt.available:
            return "active"
        return "text"

    async def stream(self):
        """Yields utterances from voice or text input."""
        if self._mode == "active":
            async for u in self._voice_stream():
                yield u
        else:
            async for u in self._text_stream():
                yield u

    async def _voice_stream(self):
        """Wake word → capture → transcribe → yield."""
        print(f"[voice] Listening for wake word: 'Hey Jarvis'")
        loop = asyncio.get_event_loop()

        while True:
            try:
                # Capture audio in thread pool (blocking)
                audio = await loop.run_in_executor(
                    None, lambda: self.mic.capture_utterance(timeout=3.0)
                )

                if not audio:
                    continue

                # Save temp and transcribe
                tmp = Path("/tmp/jarvis_audio.wav")
                self._save_wav(audio, tmp)
                text = self.stt.transcribe_file(str(tmp))

                if not text:
                    continue

                # Wake word check
                if self.wake.is_wake_phrase(text):
                    command = self.wake.strip_wake_phrase(text)
                    if command:
                        yield command
                    else:
                        # Capture follow-up utterance
                        print("[voice] Wake word detected. Listening...")
                        audio2 = await loop.run_in_executor(
                            None, lambda: self.mic.capture_utterance(timeout=8.0)
                        )
                        if audio2:
                            self._save_wav(audio2, tmp)
                            command = self.stt.transcribe_file(str(tmp))
                            if command:
                                yield command

            except (KeyboardInterrupt, GeneratorExit):
                break
            except Exception as e:
                print(f"[voice] Error: {e}")
                await asyncio.sleep(0.5)

    async def _text_stream(self):
        """Text input fallback."""
        print("[voice] Audio not available — text mode. Type 'Hey Jarvis <command>'")
        loop = asyncio.get_event_loop()
        while True:
            try:
                text = await loop.run_in_executor(None, lambda: input("You: "))
                text = text.strip()
                if not text:
                    continue
                # Strip wake phrase if present
                if self.wake.is_wake_phrase(text):
                    text = self.wake.strip_wake_phrase(text)
                if text:
                    yield text
            except (KeyboardInterrupt, EOFError):
                break

    def _save_wav(self, pcm: bytes, path: Path):
        """Save raw PCM to WAV file for Whisper."""
        import wave
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(16000)
            wf.writeframes(pcm)
