"""Progress bar and time estimate for the terminal."""
import logging
import shutil
import sys
import threading
import time

# Typical seconds on the lab PC (December 2026). Only the first estimate depends on
# these; after that the estimate follows the speed of the current run.
SECONDS_PER_CROP = 0.09
SECONDS_PER_GRADE = 0.25
SECONDS_MODEL_LOAD = 25

TRUST = 30      # seconds of work before the measured speed counts as much as the typical one


def format_time(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min {seconds % 60:02d} s"
    return f"{seconds // 3600} h {seconds % 3600 // 60:02d} min"


def clock_after(seconds):
    return time.strftime("%H:%M", time.localtime(time.time() + seconds))


class Progress:
    """Work is measured in expected seconds, so slow steps move the bar further."""

    def __init__(self, work, stream=None):
        """work: {module: (photos_to_crop, photos_to_grade)}"""
        self.work = {m: c * SECONDS_PER_CROP + g * SECONDS_PER_GRADE for m, (c, g) in work.items()}
        self.stream = stream or sys.stdout
        self.visible = self.stream.isatty()     # no bar when output goes to a file
        self.lock = threading.RLock()
        self.finished = 0.0         # expected seconds of finished modules
        self.current = 0.0          # expected seconds done in the current module
        self.module, self.index = "", 0
        self.started = None
        self.line = ""

    def start(self):
        """Call once the model is loaded; the speed is measured from here."""
        self.started = time.time()

    def eta(self):
        done = self.finished + self.current
        elapsed = time.time() - self.started if self.started else 0
        speed = (elapsed + TRUST) / (done + TRUST)
        return max(0.0, sum(self.work.values()) - done) * speed

    def begin_module(self, module):
        with self.lock:
            self.module, self.index, self.current = module, self.index + 1, 0.0
            self.draw()

    def advance(self, seconds):
        with self.lock:
            self.current = min(self.current + seconds, self.work[self.module])
            self.draw()

    def end_module(self):
        """Skipped photos can leave work undone, so count only what was really done."""
        with self.lock:
            self.work[self.module] = self.current
            self.finished += self.current
            self.current = 0.0

    def cropped(self):
        self.advance(SECONDS_PER_CROP)

    def graded(self):
        self.advance(SECONDS_PER_GRADE)

    def snapshot(self):
        """The current progress for the dashboard page."""
        with self.lock:
            total = sum(self.work.values())
            eta = self.eta()
            return {"percent": int(100 * (self.finished + self.current) / total) if total else 100,
                    "left": format_time(eta), "done_at": clock_after(eta),
                    "module": self.module, "index": self.index, "total": len(self.work)}

    def draw(self):
        if not self.visible:
            return
        total = sum(self.work.values())
        part = (self.finished + self.current) / total if total else 1.0
        eta = self.eta()
        bar = "#" * int(part * 25)
        text = (f"[{bar:-<25}] {part:4.0%} {format_time(eta)} left, done {clock_after(eta)}"
                f" | {self.index}/{len(self.work)} {self.module}")
        text = text[:shutil.get_terminal_size().columns - 1]    # a wrapped line cannot be erased
        self.stream.write("\r" + text.ljust(len(self.line)))
        self.stream.flush()
        self.line = text

    def clear(self):
        if self.line:
            self.stream.write("\r" + " " * len(self.line) + "\r")
            self.stream.flush()
            self.line = ""


class ConsoleHandler(logging.StreamHandler):
    """Prints log lines above the progress bar instead of through it."""
    progress = None

    def emit(self, record):
        if self.progress is None:
            return super().emit(record)
        with self.progress.lock:
            had_bar = bool(self.progress.line)
            self.progress.clear()
            super().emit(record)
            if had_bar:
                self.progress.draw()
