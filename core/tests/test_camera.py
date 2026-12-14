import asyncio

from elysia.camera import Camera, Presence


def test_presence_greets_only_after_a_real_absence():
    p = Presence(away_s=600)
    assert [p.update(True, t) for t in (0, 2, 4)] == [False, False, False]   # there when switched on: no greeting
    assert not any(p.update(False, t) for t in range(6, 700, 2))             # away for 11 minutes
    assert p.update(True, 700) is False          # one match could be a fluke
    assert p.update(True, 702) is True           # seen twice: welcome back
    assert p.update(True, 704) is False          # once only


def test_presence_short_break_is_not_greeted():
    p = Presence(away_s=600)
    p.update(True, 0), p.update(True, 2)
    p.update(False, 100)
    assert (p.update(True, 300), p.update(True, 302)) == (False, False)


class Switches:
    def __init__(self, camera_on=False):
        self.s = {"camera_on": camera_on}

    def switch(self, name, default=False):
        return self.s.get(name, default)

    def set_switch(self, name, value):
        self.s[name] = value


class FakeEye:
    def __init__(self, script):
        self.script, self.closed = list(script), False

    def sees_someone(self):
        return self.script.pop(0) if self.script else True

    def close(self):
        self.closed = True


async def test_camera_is_off_by_default_and_publishes_its_state():
    shown, eyes = [], []
    cam = Camera(Switches(), lambda *a: _rec(shown, a), _noop, eye_factory=lambda d: eyes.append(d),
                 is_available=lambda: (True, None))
    await cam.start()
    assert cam.on is False and eyes == [] and shown[-1] == (False, True, None)


async def test_switching_on_watches_greets_and_switching_off_releases_the_camera():
    greeted, shown, store = [], [], Switches()
    eye = FakeEye([True, True] + [False] * 5 + [True, True])
    clock = iter(range(0, 10_000, 200)).__next__                     # each check is 200 s later
    cam = Camera(store, lambda *a: _rec(shown, a), lambda: _rec(greeted, 1), away_minutes=10,
                 eye_factory=lambda d: eye, interval_s=0, clock=clock, is_available=lambda: (True, None))
    await cam.set_on(True)
    assert store.s["camera_on"] is True
    for _ in range(200):
        await asyncio.sleep(0.01)
        if greeted:
            break
    assert greeted == [1] and (True, True, None) in shown
    await cam.set_on(False)
    assert eye.closed and cam.on is False and store.s["camera_on"] is False and shown[-1][0] is False


async def test_missing_opencv_keeps_it_off_with_a_reason():
    shown = []
    cam = Camera(Switches(), lambda *a: _rec(shown, a), _noop, is_available=lambda: (False, "not installed"))
    await cam.set_on(True)
    assert cam.on is False and shown[-1] == (False, False, "not installed")


async def test_a_camera_that_fails_switches_itself_off():
    shown, store = [], Switches()

    def broken(device):
        raise OSError("in use")
    cam = Camera(store, lambda *a: _rec(shown, a), _noop, eye_factory=broken, interval_s=0,
                 is_available=lambda: (True, None))
    await cam.set_on(True)
    await asyncio.sleep(0.05)
    assert cam.on is False and store.s["camera_on"] is False and "in use" in shown[-1][2]


async def _rec(lst, item):
    lst.append(item)


async def _noop():
    pass
