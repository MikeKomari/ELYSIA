import sys
from pathlib import Path

import pytest

from elysia.actions.apps import AppRegistry
from elysia.config import AppEntry
from elysia.memory.store import MemoryStore

FIXTURES = Path(__file__).parent / "fixtures"
FAKE_CLAUDE = (sys.executable, str(FIXTURES / "fake_claude.py"))


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "elysia.db")
    yield s
    s.close()


class Recorder:
    def __init__(self):
        self.launched: list[str] = []
        self.commands: list[list[str]] = []
        self.code = 0

    def launch(self, target):
        self.launched.append(target)

    def run(self, cmd):
        self.commands.append(list(cmd))
        return self.code


@pytest.fixture
def recorder():
    return Recorder()


@pytest.fixture
def registry(recorder):
    apps = [AppEntry("Spotify", "spotify:", "Spotify.exe", ("music",)),
            AppEntry("WhatsApp", "whatsapp:", "WhatsApp.exe", ("whats app",))]
    return AppRegistry(apps, launcher=recorder.launch, runner=recorder.run)
