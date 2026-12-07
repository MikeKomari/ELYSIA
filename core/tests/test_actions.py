from elysia.actions.media import media_control
from elysia.actions.urls import open_url
from elysia.orchestrator import fastpath
from elysia.speech.chunker import SentenceChunker


def test_open_and_close_only_allowlisted(registry, recorder):
    assert registry.open("music").ok and recorder.launched == ["spotify:"]
    assert not registry.open("cmd.exe").ok
    assert registry.close("whats app").ok
    assert recorder.commands == [["taskkill", "/IM", "WhatsApp.exe"]]   # no /F
    recorder.code = 128
    assert "isn't running" in registry.close("Spotify").message


def test_fastpath_exact_app_only(registry):
    assert fastpath.match("Elysia, open Spotify.", registry) == fastpath.Intent("open", "Spotify")
    assert fastpath.match("please close the WhatsApp app", registry) == fastpath.Intent("close", "WhatsApp")
    assert fastpath.match("open Spotify and play jazz", registry) is None
    assert fastpath.match("open notepad", registry) is None
    assert fastpath.match("what's the weather", registry) is None


def test_urls_https_only():
    opened = []
    assert open_url("https://example.com/x", opened.append).ok
    for bad in ("http://example.com", "file:///C:/Windows", "javascript:alert(1)", "https://"):
        assert not open_url(bad, opened.append).ok
    assert opened == ["https://example.com/x"]


def test_media_control_validates():
    pressed = []
    assert media_control("volume_up", 50, press=pressed.append).ok and len(pressed) == 10
    assert not media_control("format_disk", press=pressed.append).ok


def test_chunker_emits_whole_sentences():
    c = SentenceChunker()
    out = []
    for piece in ["Spotify is ", "open. Give me a mom", "ent for the news. Three", " stories today"]:
        out += c.feed(piece)
    assert out == ["Spotify is open.", "Give me a moment for the news."]
    assert c.flush() == ["Three stories today"]
    assert SentenceChunker().feed("Hi. ") == []   # too short alone; joins the next sentence
