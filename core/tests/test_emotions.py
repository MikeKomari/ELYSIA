import pytest

from elysia import emotions
from elysia.emotions import EMOTIONS, TagParser
from elysia.ui_bridge import protocol


def run(deltas):
    p = TagParser()
    out = [x for d in deltas for x in p.feed(d)] + list(p.flush())
    return "".join(x.text for x in out), [(x.text, x.emotion) for x in out if x.text.strip()]


def test_at_least_fifteen_emotions_with_voice_tones():
    assert len(EMOTIONS) >= 15
    assert all(-50 < t.rate < 50 and 0.5 <= t.speed <= 1.5 for t in EMOTIONS.values())


def test_tags_split_across_deltas():
    text, pieces = run(["Hi <w", "ink", "> there <sa", "d>bye"])
    assert text == "Hi  there bye"
    assert pieces == [("Hi ", None), (" there ", "wink"), ("bye", "sad")]


def test_unknown_tags_are_removed_but_keep_the_current_emotion():
    text, pieces = run(["<happy>yay <Dance> ok"])
    assert text == "yay  ok" and pieces[-1][1] == "happy"


def test_less_than_sign_in_normal_text_survives():
    text, _ = run(["3 < 5 and 2<", "4 is true"])
    assert text == "3 < 5 and 2<4 is true"


def test_strip_and_tone():
    assert emotions.strip("<happy> Hello  <wink>there") == "Hello there"
    assert emotions.tone("nope") == EMOTIONS["smile"]
    assert emotions.tone("excited").speed > 1


def test_prompt_lists_every_tag():
    block = emotions.prompt_block()
    assert all(f"<{n}>" in block for n in EMOTIONS)


def test_protocol_emote():
    assert protocol.emote("wink")["name"] == "wink"
    with pytest.raises(protocol.ProtocolError):
        protocol.emote("dance")


def test_new_everyday_emotions_have_tags_and_guidance():
    from elysia.emotions import EMOTIONS, known, prompt_block, strip
    for name in ("no", "confused", "thanks", "relieved"):
        assert name in EMOTIONS and known(name.upper()) == name
    assert "<confused> when you didn't catch" in prompt_block()
    assert strip("<no> I can't open that one.") == "I can't open that one."
