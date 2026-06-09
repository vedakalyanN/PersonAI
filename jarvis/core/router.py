"""Action Router — executes Tier 0 without any model call."""
from datetime import datetime
from core.classifier import Intent


class ActionRouter:
    def __init__(self, personal=None):
        self.personal = personal

    async def execute(self, intent: Intent) -> str:
        handlers = {
            "get_time":    self._time,
            "get_weather": self._weather,
            "set_timer":   self._timer,
            "set_reminder":self._reminder,
            "stop_action": self._stop,
            "end_session": self._bye,
            "open_app":    self._open,
            "play_media":  self._play,
            "navigate":    self._navigate,
            "set_volume":  self._volume,
            "make_call":   self._call,
        }
        fn = handlers.get(intent.action, self._unknown)
        return await fn(intent)

    async def _time(self, i):
        return f"It's {datetime.now().strftime('%I:%M %p')}."

    async def _weather(self, i):
        loc = self.personal.get("location", "your location") if self.personal else "your location"
        return f"Checking weather for {loc}..."

    async def _timer(self, i):
        return "Timer set."

    async def _reminder(self, i):
        return "Reminder saved."

    async def _stop(self, i):
        return "Stopped."

    async def _bye(self, i):
        name = self.personal.get_name() if self.personal else "there"
        return f"Goodbye {name}. I'll remember everything for next time."

    async def _open(self, i):
        return f"Opening..."

    async def _play(self, i):
        return f"Playing..."

    async def _navigate(self, i):
        return f"Opening navigation..."

    async def _volume(self, i):
        return "Volume adjusted."

    async def _call(self, i):
        return "Initiating call..."

    async def _unknown(self, i):
        return f"Handling: {i.action}"
