"""
Speaker — Phase 2 TTS Pipeline

Priority:
  1. Kokoro (local, neural, best quality)
  2. pyttsx3 (local, offline, cross-platform)
  3. macOS say (Mac only)
  4. Print fallback (always works)
"""

import asyncio
import sys


class KokoroTTS:
    def __init__(self):
        self._pipeline = self._load()

    def _load(self):
        try:
            from kokoro import KPipeline
            print("[tts] Kokoro loaded")
            return KPipeline(lang_code="a")
        except ImportError:
            return None

    async def speak(self, text: str) -> bool:
        if not self._pipeline:
            return False
        try:
            import sounddevice as sd
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._sync, text)
            return True
        except Exception:
            return False

    def _sync(self, text: str):
        import sounddevice as sd
        for _, _, audio in self._pipeline(text, voice="af_heart", speed=1.05):
            sd.play(audio, samplerate=24000)
            sd.wait()

    @property
    def available(self) -> bool:
        return self._pipeline is not None


class Pyttsx3TTS:
    def __init__(self):
        self._engine = self._load()

    def _load(self):
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            engine.setProperty("volume", 0.9)
            return engine
        except Exception:
            return None

    async def speak(self, text: str) -> bool:
        if not self._engine:
            return False
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._sync, text)
            return True
        except Exception:
            return False

    def _sync(self, text: str):
        self._engine.say(text)
        self._engine.runAndWait()

    @property
    def available(self) -> bool:
        return self._engine is not None


class MacOSTTS:
    async def speak(self, text: str) -> bool:
        if sys.platform != "darwin":
            return False
        try:
            proc = await asyncio.create_subprocess_exec(
                "say", "-r", "185", "-v", "Samantha", text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
            return True
        except Exception:
            return False

    @property
    def available(self) -> bool:
        return sys.platform == "darwin"


class Speaker:
    def __init__(self):
        self._kokoro  = KokoroTTS()
        self._pyttsx3 = Pyttsx3TTS()
        self._macos   = MacOSTTS()
        self._engine  = self._pick()
        self._muted   = False
        print(f"[tts] Engine: {self._engine}")

    def _pick(self) -> str:
        if self._kokoro.available:  return "kokoro"
        if self._pyttsx3.available: return "pyttsx3"
        if self._macos.available:   return "macos"
        return "print"

    async def say(self, text: str):
        if not text or not text.strip():
            return
        print(f"\nJarvis: {text}\n")
        if self._muted:
            return
        if self._engine == "kokoro":
            if not await self._kokoro.speak(text):
                self._engine = "pyttsx3"
        if self._engine == "pyttsx3":
            if not await self._pyttsx3.speak(text):
                self._engine = "macos"
        if self._engine == "macos":
            await self._macos.speak(text)

    def mute(self):   self._muted = True
    def unmute(self): self._muted = False

    @property
    def engine(self) -> str:
        return self._engine
