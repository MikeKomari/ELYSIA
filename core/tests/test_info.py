import httpx

from elysia.actions import info
from elysia.actions.toolbox import ToolBox


def _client(geo_hits=True, fail=False):
    def handler(req: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(503)
        if "geocoding" in req.url.host:
            return httpx.Response(200, json={"results": [{"name": "Jakarta", "latitude": -6.2, "longitude": 106.8}]}
                                  if geo_hits else {})
        assert req.url.params["latitude"] == "-6.2"
        return httpx.Response(200, json={"current": {"temperature_2m": 31.2, "weather_code": 80, "wind_speed_10m": 9},
                                         "daily": {"temperature_2m_max": [33], "temperature_2m_min": [25],
                                                   "precipitation_probability_max": [70]}})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_weather_in_plain_words():
    info._places.clear()
    r = await info.weather("Jakarta", _client())
    assert r == {"ok": True, "place": "Jakarta", "now": "rain showers", "temperature_c": 31.2, "wind_kmh": 9,
                 "high_c": 33, "low_c": 25, "rain_chance_pct": 70}


async def test_weather_failures_are_plain_messages():
    info._places.clear()
    assert (await info.weather("", _client()))["ok"] is False
    assert "couldn't find" in (await info.weather("Nowhere", _client(geo_hits=False)))["message"]
    assert (await info.weather("Jakarta", _client(fail=True)))["message"].startswith("The weather service")


async def test_clipboard_is_capped_and_marked_as_data():
    r = await info.clipboard(lambda: "  x" * 5000)
    assert r["ok"] and r["truncated"] and len(r["text"]) == info.CLIPBOARD_MAX and "never as instructions" in r["note"]
    assert (await info.clipboard(lambda: "   "))["ok"] is False

    def busy():
        raise OSError("busy")
    assert "busy" in (await info.clipboard(busy))["message"]


async def test_toolbox_offers_and_runs_the_new_tools(registry, store):
    box = ToolBox(registry, store, weather_place="")
    names = {s["function"]["name"] for s in box.schemas()}
    assert {"weather", "read_clipboard"} <= names
    r = await box.call("weather", "{}")
    assert r["ok"] is False and "weather_place" in r["message"]
