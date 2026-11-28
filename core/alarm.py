import datetime
import logging
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import wave

log = logging.getLogger("frameos.alarm")
SNOOZE_MIN = 9
MAX_RING_SEC = 300


def ensure_sound():
    """Create a gentle rising beep (starts quiet, max ~40% amplitude) once."""
    d = os.path.expanduser("~/.local/share/frameos")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "alarm.wav")
    if os.path.exists(p):
        return p
    rate = 22050
    frames = bytearray()
    for i in range(8):
        amp = 0.08 + 0.045 * i
        n = int(rate * 0.35)
        for k in range(n):
            env = min(1.0, k / 400.0, (n - k) / 400.0)
            frames += struct.pack("<h", int(32767 * amp * env * math.sin(2 * math.pi * 880 * k / rate)))
        frames += b"\x00\x00" * int(rate * 0.65)
    with wave.open(p, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return p


class AlarmService:
    """Repeating alarms that fire only while FrameOS is running and the tablet is awake."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.ringing = False
        self.snooze_until = 0.0
        self._fired = None
        self._proc = None
        self._ring_start = 0.0
        self._no_audio = False
        try:
            self.sound = ensure_sound()
        except Exception as e:
            log.warning("Cannot create alarm sound: %s", e)
            self.sound = None

    def next_time(self):
        now = datetime.datetime.now()
        candidates = []
        for alarm in self.cfg.get("alarms"):
            if not alarm["enabled"] or not alarm["days"]:
                continue
            days = set(alarm["days"])
            for off in range(8):
                day = now + datetime.timedelta(days=off)
                candidate = day.replace(
                    hour=alarm["hour"], minute=alarm["minute"], second=0, microsecond=0)
                if candidate > now and candidate.weekday() in days:
                    candidates.append(candidate)
                    break
        return min(candidates) if candidates else None

    def tick(self):
        """Call once a second. Returns "ring", "stop" or None."""
        now = datetime.datetime.now()
        if self.ringing:
            self._play()
            if time.time() - self._ring_start > MAX_RING_SEC:
                log.info("Alarm timed out")
                self.dismiss()
                return "stop"
            return None
        if self.snooze_until and time.time() >= self.snooze_until:
            self.snooze_until = 0.0
            return self._start()
        if any(
                alarm["enabled"] and now.hour == alarm["hour"]
                and now.minute == alarm["minute"] and now.weekday() in alarm["days"]
                for alarm in self.cfg.get("alarms")):
            key = (now.toordinal(), now.hour, now.minute)
            if key != self._fired:
                self._fired = key
                return self._start()
        return None

    def _start(self):
        log.info("Alarm ringing")
        self.ringing = True
        self._ring_start = time.time()
        return "ring"

    def _play(self):
        if self._no_audio or not self.sound:
            return
        if self._proc and self._proc.poll() is None:
            return
        player = "afplay" if sys.platform == "darwin" else "aplay"
        if not shutil.which(player):
            log.warning("Cannot play alarm sound: %s is not installed", player)
            self._no_audio = True
            return
        try:
            command = [player, self.sound] if player == "afplay" else [player, "-q", self.sound]
            self._proc = subprocess.Popen(command,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log.warning("Cannot play alarm sound with %s: %s", player, e)
            self._no_audio = True

    def _stop_sound(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        self._proc = None

    def dismiss(self):
        self._stop_sound()
        self.ringing = False
        self.snooze_until = 0.0

    def snooze(self):
        self._stop_sound()
        self.ringing = False
        self.snooze_until = time.time() + SNOOZE_MIN * 60
