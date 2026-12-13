"""python -m unittest discover -s tests   (needs only Pillow, runs anywhere)"""
import copy
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import panel

NOW = datetime(2026, 12, 13, 10, 34)


def answer(online=True, mode="motion", active=False, standby=True, error=None, last="2026-12-13T10:12:00", enabled=True):
    return {
        "cameras": [{"id": "cam-0", "name": "Door", "enabled": enabled, "online": online,
                     "motion": {"last_motion_at": last},
                     "recording": {"mode": mode, "active": active, "standby": standby, "error": error}}],
        "storage": {"recordings_bytes": 20 * 1024 ** 3, "max_storage_gb": 40, "motion_clips_count": 38,
                    "max_retention_days": 7},
    }


class Status(unittest.TestCase):
    def after(self, *steps, at):
        w = panel.EyezWatch(0)
        for mono, data in steps:
            w.observe(data, mono)
        return w.view(NOW, at, 50)

    def test_healthy(self):
        v = self.after((1, answer()), at=2)
        self.assertEqual((v["state"], v["title"], v["big"], v["storage"]), ("ok", "Watching", "10:12 AM", "20 of 40 GB"))
        self.assertEqual(self.after((1, answer(active=True, standby=False)), at=2)["title"], "Recording")

    def test_recording_off_is_never_green(self):
        v = self.after((1, answer(mode="off", standby=False)), at=999)
        self.assertEqual((v["state"], v["title"]), ("off", "Not recording"))
        self.assertEqual(self.after((1, answer(enabled=False)), at=999)["state"], "off")

    def test_camera_down(self):
        steps = (1, answer()), (100, answer(online=False))
        self.assertEqual(self.after(*steps, at=105)["state"], "ok")
        v = self.after(*steps, at=340)
        self.assertEqual((v["state"], v["title"], v["label"], v["big"]),
                         ("alert", "Camera down", "Since 10:30 AM", "Offline 4 min"))
        self.assertEqual(self.after(*steps, (350, answer()), at=351)["state"], "ok")

    def test_camera_down_beats_recording_off(self):
        self.assertEqual(self.after((1, answer(online=False, mode="off", standby=False)), at=60)["title"], "Camera down")

    def test_already_down_at_start_does_not_claim_a_start_time(self):
        v = self.after((1, answer(online=False)), at=241)
        self.assertEqual((v["label"], v["big"]), ("Since before 10:30 AM", "Offline"))

    def test_eyez_down(self):
        self.assertEqual(self.after((1, None), at=30)["title"], "Starting")
        self.assertEqual(self.after((1, None), at=95)["title"], "EYEz down")
        self.assertEqual(self.after((1, answer()), (10, None), at=40)["state"], "ok")
        self.assertEqual(self.after((1, answer()), (10, None), at=101)["state"], "alert")

    def test_recorder_failing(self):
        v = self.after((1, answer()), (10, answer(standby=False, error="disk full")), at=100)
        self.assertEqual((v["state"], v["title"]), ("alert", "Not saving"))

    def test_no_motion_yet(self):
        self.assertEqual(self.after((1, answer(last=None)), at=2)["big"], "None yet")


class Paging(unittest.TestCase):
    def test_rotation_pause_and_alert(self):
        p = panel.Pager(10, 0)
        p.step([], False, 10)
        self.assertEqual(p.page, "weather")
        p.step(["hold"], False, 11)
        p.step([], False, 99)
        self.assertEqual(p.page, "weather")
        p.step([], True, 100)
        self.assertEqual((p.page, p.paused), ("eyez", False))
        p.step([], True, 150)
        self.assertEqual(p.page, "eyez")
        p.step(["tap"], True, 151)
        self.assertEqual(p.page, "clock")
        p.step([], True, 162)
        self.assertEqual(p.page, "eyez")
        p.step([], False, 163)
        p.step([], False, 173)
        self.assertEqual(p.page, "clock")


WX = {"temp": 50, "code": 0, "days": [
    {"date": f"2026-12-{13 + i}", "code": c, "hi": 60, "lo": 36, "sunrise": f"2026-12-{13 + i}T07:13",
     "sunset": f"2026-12-{13 + i}T16:50"} for i, c in enumerate((3, 0, 61, 95, 73))]}


class Drawing(unittest.TestCase):
    def test_day_and_night(self):
        for hour, minute, want in ((7, 12, False), (7, 13, True), (16, 49, True), (16, 50, False), (23, 0, False)):
            for wx in (WX, dict(WX, days=WX["days"][:1])):
                self.assertEqual(panel.is_daytime(wx, datetime(2026, 12, 16, hour, minute)), want)
        self.assertTrue(panel.is_daytime(None, NOW))

    def test_every_page_draws(self):
        w = panel.EyezWatch(0)
        waiting = w.view(NOW, 1)
        w.observe(answer(), 1)
        for wx in (None, WX, dict(WX, temp=104, code=2), dict(copy.deepcopy(WX), temp=-12, days=[])):
            for day in (True, False):
                for page in panel.PAGES:
                    for v in (waiting, w.view(NOW, 2, 50)):
                        self.assertEqual(panel.draw(page, "Springfield", wx, None, v, NOW, day).size, (320, 480))


if __name__ == "__main__":
    unittest.main()
