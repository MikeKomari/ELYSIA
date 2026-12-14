import asyncio
import math
from array import array

from elysia.audio import pcm
from elysia.audio.devices import AudioUnavailable
from elysia.orchestrator.voice import CANT_HEAR, DIDNT_CATCH, VoiceConfig, VoiceLoop
from elysia.speech.endpoint import EndpointConfig
from elysia.speech.speaker import VoiceSpeaker
from elysia.speech.stt import SttError
from elysia.speech.tts import TtsError


def tone(a):
    return array("h", [int(a * math.sin(i / 5)) for i in range(pcm.FRAME_SAMPLES)]).tobytes()


SILENCE, VOICE, WAKE = tone(0), tone(8000), tone(1234)


# ---------------- speaker ----------------
class FakeSynth:
    def __init__(self, name, fail=None, delay=0.0, rate=100):
        self.name, self.fail, self.delay, self.sample_rate, self.calls = name, fail, delay, rate, []

    async def stream(self, text, tone=None):
        self.calls.append(text)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail
        yield f"{self.name}:{text}".encode()


class FakePlayer:
    def __init__(self, hold=0.0):
        self.played, self.stopped, self.hold = [], 0, hold

    async def play(self, chunks, rate, on_level=None):
        async for c in chunks:
            self.played.append(c.decode())
            if self.hold:
                await asyncio.sleep(self.hold)

    def stop(self):
        self.stopped += 1


async def test_sentences_play_in_order_without_blocking_the_caller():
    player = FakePlayer(hold=0.01)
    spk = VoiceSpeaker([FakeSynth("fish")], player)
    await spk.say("One.")
    await spk.say("Two.")
    assert player.played == []          # say() only queues
    await spk.finish()
    assert player.played == ["fish:One.", "fish:Two."]


async def test_falls_back_to_edge_and_skips_fish_for_a_while():
    t = [0.0]
    fish, edge, player = FakeSynth("fish", fail=TtsError("402")), FakeSynth("edge"), FakePlayer()
    spk = VoiceSpeaker([fish, edge], player, clock=lambda: t[0], retry_after_s=60)
    await spk.say("A.")
    await spk.say("B.")
    await spk.finish()
    assert player.played == ["edge:A.", "edge:B."] and fish.calls == ["A."]   # B did not wait on Fish again
    t[0] = 61
    await spk.say("C.")
    await spk.finish()
    assert fish.calls == ["A.", "C."]


async def test_slow_first_audio_counts_as_down():
    fish, edge, player = FakeSynth("fish", delay=0.2), FakeSynth("edge"), FakePlayer()
    spk = VoiceSpeaker([fish, edge], player, first_audio_s=0.05)
    await spk.say("Hi.")
    await spk.finish()
    assert player.played == ["edge:Hi."]


async def test_all_voices_down_means_subtitles_only():
    player = FakePlayer()
    spk = VoiceSpeaker([FakeSynth("fish", fail=TtsError("x")), FakeSynth("edge", fail=TtsError("y"))], player)
    await spk.say("Hi.")
    await spk.finish()
    assert player.played == []


async def test_stop_drops_the_queue():
    player = FakePlayer(hold=0.2)
    spk = VoiceSpeaker([FakeSynth("fish")], player)
    for s in ["One.", "Two.", "Three."]:
        await spk.say(s)
    await asyncio.sleep(0.05)
    await spk.stop()
    await spk.finish()
    assert player.stopped == 1 and player.played == ["fish:One."]


# ---------------- voice loop ----------------
class FakeMic:
    def __init__(self, frames, fail=False):
        self._frames, self.fail = frames, fail

    async def frames(self):
        if self.fail:
            raise AudioUnavailable("no device")
        for f in self._frames:
            yield f
            await asyncio.sleep(0)
        await asyncio.Event().wait()   # a real microphone never ends


class FakeConv:
    def __init__(self):
        self.busy, self.submitted, self.lines, self.cancels = False, [], [], []

    def submit(self, text):
        self.submitted.append(text)

        async def turn():
            return "ok"
        return asyncio.ensure_future(turn())

    async def cancel(self, state="idle"):
        self.cancels.append(state)

    async def say_line(self, text):
        self.lines.append(text)


class FakeSignet:
    def __init__(self):
        self.states, self.levels = [], []

    async def set_state(self, s, reason=None):
        self.states.append((s, reason))

    async def level(self, l):
        self.levels.append(l)


class FakeStt:
    name = "fake"

    def __init__(self, text="open spotify", fail=False):
        self.text, self.fail, self.audio = text, fail, []

    async def transcribe(self, wav):
        self.audio.append(wav)
        if self.fail:
            raise SttError("down")
        return self.text


class FakeWake:
    def detect(self, frame):
        return frame is WAKE


def vad(frame):
    return 1.0 if frame is VOICE else 0.0


CFG = VoiceConfig(endpoint=EndpointConfig(start_timeout_s=0.8, end_silence_ms=320), followup_s=0.4)


async def run_loop(frames, stt=None, wake=FakeWake(), conv=None, activate_at=None):
    conv, sig, stt = conv or FakeConv(), FakeSignet(), stt or FakeStt()
    loop = VoiceLoop(conv, sig, lambda: FakeMic(frames), vad, stt, wake, CFG)
    if activate_at is not None:
        orig = loop._on_frame

        async def hook(frame, n=[0]):
            n[0] += 1
            if n[0] == activate_at:
                loop.activate()
            await orig(frame)
        loop._on_frame = hook
    task = asyncio.create_task(loop.run())
    await asyncio.sleep(0.3)
    task.cancel()
    return loop, conv, sig, stt


async def test_wake_word_then_utterance_becomes_a_turn_then_followup_times_out():
    frames = [SILENCE] * 3 + [WAKE] + [VOICE] * 6 + [SILENCE] * 4 + [SILENCE] * 20
    loop, conv, sig, stt = await run_loop(frames)
    assert conv.submitted == ["open spotify"]
    states = [s for s, _ in sig.states]
    assert states[:2] == ["listening", "thinking"]
    assert ("listening", "followup") in sig.states and states[-1] == "idle"
    assert stt.audio[0][:4] == b"RIFF" and any(l > 0 for l in sig.levels)


async def test_nothing_is_sent_before_activation():
    stt = FakeStt()
    loop, conv, sig, _ = await run_loop([VOICE] * 30, stt=stt, wake=None)
    assert stt.audio == [] and conv.submitted == [] and sig.states == []


async def test_hotkey_or_click_starts_listening_without_the_wake_word():
    frames = [SILENCE] * 2 + [VOICE] * 6 + [SILENCE] * 30
    conv, sig, opened = FakeConv(), FakeSignet(), []
    loop = VoiceLoop(conv, sig, lambda: FakeMic(frames if not opened.append(1) and len(opened) == 1 else [SILENCE] * 30),
                     vad, FakeStt(), None, CFG)
    task = asyncio.create_task(loop.run())
    await asyncio.sleep(0.05)
    assert opened == []                       # push to talk: microphone closed until activated
    loop.activate()
    await asyncio.sleep(0.3)
    task.cancel()
    assert ("listening", "activate") in sig.states and conv.submitted == ["open spotify"]
    assert loop.mode == loop.IDLE and not loop._mic_wanted.is_set()   # closed again after the follow-up


async def test_push_to_talk_closes_the_mic_while_she_answers_and_reopens_for_the_followup():
    closed: list[int] = []

    class TrackedMic(FakeMic):
        async def frames(self):
            try:
                async for f in super().frames():
                    yield f
            finally:
                closed.append(1)

    frames = [VOICE] * 6 + [SILENCE] * 30
    conv, sig, opened = FakeConv(), FakeSignet(), []
    loop = VoiceLoop(conv, sig, lambda: TrackedMic(frames if not opened.append(1) and len(opened) == 1 else [SILENCE] * 30),
                     vad, FakeStt(), None, CFG)
    task = asyncio.create_task(loop.run())
    loop.activate()
    await asyncio.sleep(0.3)
    task.cancel()
    assert len(opened) == 2 and len(closed) == 2     # once for the question, once for the follow-up window


async def test_push_to_talk_missing_microphone_waits_for_the_next_press():
    conv, sig, opened = FakeConv(), FakeSignet(), []
    loop = VoiceLoop(conv, sig, lambda: opened.append(1) or FakeMic([], fail=True), vad, FakeStt(), None, CFG)
    task = asyncio.create_task(loop.run())
    loop.activate()
    await asyncio.sleep(0.05)
    task.cancel()
    assert ("error", "mic") in sig.states and conv.lines == [CANT_HEAR] and opened == [1]


async def test_unclear_speech_gets_a_short_apology():
    frames = [WAKE] + [VOICE] * 6 + [SILENCE] * 30
    loop, conv, sig, _ = await run_loop(frames, stt=FakeStt(fail=True))
    assert conv.lines == [DIDNT_CATCH] and conv.submitted == []


async def test_activation_while_busy_interrupts_her():
    conv = FakeConv()
    conv.busy = True
    sig = FakeSignet()
    loop = VoiceLoop(conv, sig, lambda: FakeMic([]), vad, FakeStt(), None, CFG)
    loop.activate()
    await asyncio.sleep(0)
    assert conv.cancels == ["listening"] and loop._pending_activation


async def test_missing_microphone_shows_error_and_retries():
    conv, sig, sleeps = FakeConv(), FakeSignet(), []

    async def sleep(s):
        sleeps.append(s)
        if len(sleeps) >= 2:
            raise asyncio.CancelledError

    loop = VoiceLoop(conv, sig, lambda: FakeMic([], fail=True), vad, FakeStt(), FakeWake(), CFG, sleep=sleep)
    try:
        await loop.run()
    except asyncio.CancelledError:
        pass
    assert ("error", "mic") in sig.states and conv.lines == [CANT_HEAR] and sleeps == [10.0, 10.0]


async def test_mute_closes_the_microphone_and_ignores_activation():
    opened = []

    class CountingMic(FakeMic):
        async def frames(self):
            opened.append(1)
            async for f in super().frames():
                yield f
    conv, sig, stt = FakeConv(), FakeSignet(), FakeStt()
    loop = VoiceLoop(conv, sig, lambda: CountingMic([WAKE] + [VOICE] * 6 + [SILENCE] * 30), vad, stt, FakeWake(), CFG)
    loop.set_muted(True)
    task = asyncio.create_task(loop.run())
    await asyncio.sleep(0.2)
    loop.activate()
    await asyncio.sleep(0.1)
    assert opened == [] and conv.submitted == [] and stt.audio == []
    loop.set_muted(False)
    await asyncio.sleep(0.3)
    task.cancel()
    assert opened == [1] and conv.submitted == ["open spotify"]
