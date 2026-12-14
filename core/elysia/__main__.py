"""Run the ELYSIA core.

    python -m elysia            # normal run (the Tauri UI will launch itself here in step 5)
    python -m elysia --dev      # also serves the prototype page (with the 3D model) and prints its URL
    python -m elysia --dev --open   # same, and opens it in the browser (what start.cmd does)
    python -m elysia --app      # started by the desktop app: prints one ELYSIA_APP line with the page link,
                                # and shuts down cleanly when the app closes stdin

Talk to ELYSIA with the wake word, the hotkey or a click on the signet, or type in this terminal.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from urllib.parse import quote

from . import __version__, config, logs, paths, persona
from .actions.apps import AppRegistry
from .actions.toolbox import ToolBox
from .brain.api_brain import ApiBrain
from .brain.failover import FailoverBrain
from .brain.session import ClaudeSession, write_mcp_config
from .secrets import KNOWN, get_secret
from .settings_store import SettingsService
from .memory.store import MemoryStore
from .orchestrator.core import Orchestrator
from .ui_bridge.server import UiBridge
from .wake.hotkey import GlobalHotkey
from . import console, envfile, voice_setup
from .camera import Camera

log = logging.getLogger("elysia")


async def run(dev: bool, open_page: bool = False, app: bool = False) -> None:
    dev = dev or app
    env_names = envfile.load(envfile.default_path())
    settings = config.load_settings()
    log_path = logs.setup(settings.log_level)
    log.info("ELYSIA core %s starting (log: %s)", __version__, log_path)
    if env_names:
        log.info("loaded from .env: %s", ", ".join(env_names))   # names only, never values

    store = MemoryStore(paths.db_path())
    registry = AppRegistry(config.load_apps())
    mcp_config = write_mcp_config(paths.data_dir() / "mcp.json", settings.extra_mcp_servers)
    prompt = persona.system_prompt(store.profile())
    claude = ClaudeSession(settings.claude_command, settings.model, mcp_config, prompt,
                           paths.workspace_dir(), settings.turn_timeout_seconds)
    backup = ApiBrain(settings.backup_base_url, settings.backup_model, get_secret("nous_api_key"),
                      ToolBox(registry, store, web_search=True, weather_place=settings.weather_place), prompt)
    if settings.brain == "backup":
        brain = backup
    elif settings.brain == "claude" or not backup.configured:
        if settings.brain == "auto":
            log.warning("no backup key (nous_api_key): running without a backup brain")
        brain = claude
    else:
        brain = FailoverBrain(claude, backup, store.recent_turns, settings.failover_cooldown_minutes * 60)
    signet = paths.repo_root() / "prototype" / "signet"
    bridge = UiBridge(port=settings.ui_port, allow_file_origin=dev,
                      static_root=signet if dev and signet.is_dir() else None)
    orch = Orchestrator(bridge, brain, registry, store)
    orch.on_announce = lambda text: print(console.elysia_says(text), flush=True)
    voice = voice_setup.build(settings, orch, bridge)
    for note in voice.notes:
        log.warning("voice: %s", note)
    if voice.speaker:
        orch.speaker = voice.speaker
    hotkey = None
    voice_task = None
    if voice.loop:
        orch.on_activate = voice.loop.activate
        orch.on_mute = voice.loop.set_muted
        voice.loop.set_muted(store.switch("mic_muted"))   # R-16: a mute survives a restart
        hotkey = GlobalHotkey([settings.hotkey, settings.hotkey_fallback], voice.loop.activate)
    settings_svc = SettingsService(paths.data_dir() / "settings.yaml", settings, bridge.show_settings,
                                   key_status=lambda: {k.removesuffix("_api_key"): bool(get_secret(k)) for k in KNOWN},
                                   speech_out=voice.speaker is not None)

    async def route(msg):
        if msg["type"] in ("get_settings", "set_settings"):
            await settings_svc.handle(msg)
        else:
            await orch.on_ui(msg)
    bridge.on_inbound = route
    await bridge.start()
    await settings_svc.publish()
    await bridge.mic(store.switch("mic_muted"))
    camera = Camera(store, bridge.camera, orch.greet_back, settings.camera_device, settings.camera_away_minutes)
    orch.on_camera = camera.set_on
    await camera.start()                                   # off unless the owner switched it on (ADR 0025)

    print(console.banner(), flush=True)
    if dev:
        page = bridge.page_url or (signet / "index.html").as_uri()
        link = f"{page}?ws={bridge.port}&token={quote(bridge.token)}"
        print(f"{console.hint('Open the signet:')}\n  {link}\n", flush=True)
        if open_page:
            import webbrowser
            webbrowser.open(link)
        if app:
            import json
            print("ELYSIA_APP " + json.dumps({"url": link}), flush=True)   # read by the desktop app only

    await bridge.set_state("boot")
    await asyncio.sleep(1.8)   # matches the signet's boot animation
    await bridge.set_state("idle")
    restore = asyncio.create_task(orch.quick.restore())   # timers saved before the last shutdown  # noqa: F841
    if voice.loop:
        registered = await hotkey.start() if hotkey else None
        voice_task = asyncio.create_task(voice.loop.run())
        ways = (["say her name"] if voice.loop.wake else []) + ([f"press {registered}"] if registered else [])
        ways += ["click the signet", "or type here"]
        print(console.hint(f"Talk to ELYSIA: {', '.join(ways)} (Ctrl+C to quit)."), flush=True)
    else:
        print(console.hint("Type to ELYSIA (Ctrl+C to quit)."), flush=True)

    loop = asyncio.get_running_loop()
    try:
        while True:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:
                if app:
                    log.info("desktop app closed: shutting down")
                    break                      # the app closed our stdin: it is quitting
                await asyncio.Event().wait()   # stdin closed otherwise: keep serving the UI
            if line.strip():
                reply = await orch.submit(line)
                print(console.elysia_says(reply), flush=True)
    finally:
        if voice_task:
            voice_task.cancel()
        if hotkey:
            hotkey.stop()
        await camera.stop()
        await brain.stop()
        await bridge.stop()
        if orch.conversation_id:
            store.end_conversation(orch.conversation_id)
        store.close()


def main() -> None:
    ap = argparse.ArgumentParser(prog="elysia", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", action="store_true", help="serve the prototype page over http on the bridge port and print its URL")
    ap.add_argument("--open", action="store_true", help="with --dev: open the page in the default browser")
    ap.add_argument("--app", action="store_true", help="run under the desktop app (implies --dev)")
    args = ap.parse_args()
    try:
        asyncio.run(run(args.dev, args.open, args.app))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
