"""Yayin yapmadan tum akisi sinar: python -m unittest"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import bot
import instagram
import sources
import photos
import writer

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=sources.TZ)


def make(key, title, kind="event", hours=5):
    return sources.item(key, "Test", title, "text", "https://x", NOW + timedelta(hours=hours), kind)


def draft(n, **kw):
    return writer.Draft(**{**dict(id=n, publish=True, sensitive=False, reason="r", category="Events", priority=5,
                                  headline=f"Headline {n}", points=["one", "two"], caption="Body.",
                                  photo_ids=[], stale_after=None), **kw})


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for p in (mock.patch.object(bot, "ROOT", root), mock.patch.object(bot, "STATE", root / "state.json"),
                  mock.patch.dict(bot.CFG, {"instagram_username": "u"}),
                  mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "t", "MEDIA_BASE_URL": "https://img"})):
            p.start()
            self.addCleanup(p.stop)

    def prepare(self, items, drafts, accurate=True, now=NOW):
        def ask(model, system, text, schema):
            if schema is writer.Drafts:
                return writer.Drafts(drafts=drafts)
            return writer.Check(accurate=accurate, problems=[] if accurate else ["wrong"])
        with mock.patch.object(sources, "collect", return_value=items), mock.patch.object(writer, "ask", ask):
            bot.prepare(now)
        return bot.load()

    def test_highest_priority_first_and_no_repeat(self):
        items = [make("a", "A"), make("b", "B")]
        s = self.prepare(items, [draft(0), draft(1, priority=9)])
        self.assertEqual([p["headline"] for p in s["posts"]], ["Headline 1"])
        self.assertTrue((bot.ROOT / s["posts"][0]["media"]).exists())
        with mock.patch.object(writer, "write", side_effect=AssertionError("tekrar soruldu")):
            with mock.patch.object(sources, "collect", return_value=items):
                bot.prepare(NOW)

    def test_rejected_sensitive_inaccurate_are_dropped(self):
        s = self.prepare([make("a", "A"), make("b", "B")], [draft(0, publish=False), draft(1, sensitive=True)])
        self.assertEqual((s["queue"], s["posts"]), ([], []))
        s = self.prepare([make("c", "C")], [draft(0)], accurate=False)
        self.assertEqual((s["queue"], s["posts"]), ([], []))

    def test_night_holds_posts_but_not_alerts(self):
        night = NOW.replace(hour=3)
        s = self.prepare([make("a", "A", hours=30)], [draft(0)], now=night)
        self.assertEqual((len(s["queue"]), len(s["posts"])), (1, 0))
        s = self.prepare([make("w", "Flood", "alert")], [draft(0, category="Weather")], now=night)
        self.assertEqual(len(s["posts"]), 1)

    def test_stale_after_shortens_life(self):
        early = NOW.replace(hour=3)
        s = self.prepare([make("a", "A", hours=30), make("b", "B", hours=30), make("c", "C", hours=30)],
                         [draft(0, stale_after="2027-01-02T14:00:00"), draft(1, stale_after="2027-01-01T14:00:00"),
                          draft(2, stale_after="bozuk")], now=early)
        self.assertEqual([q["headline"] for q in s["queue"]], ["Headline 0", "Headline 2"])
        self.assertEqual(bot.when(s["queue"][0]["expires"]), NOW.replace(hour=14))

    def test_expired_items_leave_queue(self):
        self.prepare([make("a", "A", hours=20)], [draft(0)], now=NOW.replace(hour=3))
        s = self.prepare([], [], now=NOW + timedelta(hours=21))
        self.assertEqual((s["queue"], s["posts"]), ([], []))

    def test_daily_limit(self):
        n = bot.CFG["max_posts_per_day"]
        posts = [{"time": NOW.isoformat(), "status": "published", "headline": "h"}] * n
        bot.save({"seen": {}, "queue": [], "posts": posts})
        s = self.prepare([make("a", "A")], [draft(0)])
        self.assertEqual((len(s["posts"]), len(s["queue"])), (n, 1))

    def test_posts_are_spread_over_the_day(self):
        with mock.patch.dict(bot.CFG, {"posting_hours": [7, 22], "max_posts_per_day": 10}):
            sent = []
            for h in range(24):
                if len(sent) < bot.allowed_by_now(h):
                    sent.append(h)
        self.assertEqual(sent, [7, 9, 10, 12, 13, 15, 16, 18, 19, 21])

    def test_minimum_gap_between_posts(self):
        bot.save({"seen": {}, "queue": [], "posts": [{"time": NOW.isoformat(), "status": "published", "headline": "h"}]})
        s = self.prepare([make("a", "A")], [draft(0)], now=NOW + timedelta(minutes=30))
        self.assertEqual((len(s["posts"]), len(s["queue"])), (1, 1))
        s = self.prepare([], [], now=NOW + timedelta(minutes=46))
        self.assertEqual((len(s["posts"]), len(s["queue"])), (2, 0))

    def test_publish_once(self):
        self.prepare([make("a", "A")], [draft(0)])
        calls = []

        def call(method, path, token, **kw):
            calls.append((method, path, kw))
            return {"me/assigned_instagram_accounts": {"data": [{"id": "1", "username": "u"}]}, "1/media": {"id": "box"},
                    "box": {"status_code": "FINISHED"}, "1/media_publish": {"id": "99"}}[path]
        with mock.patch.object(instagram, "wait_public"), mock.patch.object(instagram, "call", call):
            bot.publish()
            bot.publish()
        self.assertEqual(sum(c[1] == "1/media_publish" for c in calls), 1)
        self.assertTrue(calls[1][2]["image_url"].startswith("https://img/posts/"))
        self.assertEqual(bot.load()["posts"][0]["status"], "published")

    def test_photo_posts_alternate_reel_and_image(self):
        kinds = []

        def video(post, path):
            Path(path).write_bytes(b"x")
        with mock.patch.object(bot.design, "render_video", video):
            for n in range(5):
                s = self.prepare([make(str(n), str(n), hours=10)],
                                 [draft(0, photo_ids=["city-hall", "payrow-plaza", "civic-center"])],
                                 now=NOW + timedelta(hours=n))
                s["posts"][-1]["status"] = "published"
                bot.save(s)
                kinds.append(s["posts"][-1]["media"][-3:])
        self.assertEqual(kinds, ["mp4", "jpg", "mp4", "jpg", "jpg"])
        self.assertEqual([p["photo_id"] for p in s["posts"][:3]], ["city-hall", "payrow-plaza", "civic-center"])
        self.assertEqual(len(list((bot.ROOT / "posts").iterdir())), 1)
        self.assertIn("CC BY-SA 2.0", bot.caption(s["posts"][0]))

    def test_alert_is_never_a_reel(self):
        s = self.prepare([make("w", "Flood", "alert")], [draft(0, category="Weather", photo_ids=["city-hall"])])
        self.assertTrue(s["posts"][0]["media"].endswith(".jpg"))

    def test_source_photo_needs_permission(self):
        post = {"source": "ArtsQuest", "url": "https://x", "photo_ids": ["steelstacks", "uydurma"]}
        with mock.patch.object(photos, "from_source", return_value={"id": None}) as f:
            self.assertEqual(photos.choose(post, [], [], ".")["id"], "steelstacks")
            f.assert_not_called()
            photos.choose(post, [], ["ArtsQuest"], ".")
            f.assert_called_once()

    def test_image_text_has_only_drawable_letters(self):
        self.assertEqual(bot.design.plain("Musikfest Café – El Día"), "Musikfest Cafe - El Dia")

    def test_photo_is_not_repeated_back_to_back(self):
        self.assertIsNone(photos.from_archive(["steelstacks"], ["steelstacks"]))

    def test_reel_parameters(self):
        calls = []

        def call(method, path, token, **kw):
            calls.append(kw)
            return {"data": [{"id": "1", "username": "u"}], "id": "9", "status_code": "FINISHED"}
        with mock.patch.object(instagram, "wait_public"), mock.patch.object(instagram, "call", call):
            instagram.publish("https://img/a.mp4", "c", "t", True)
        self.assertEqual((calls[1]["media_type"], calls[1]["video_url"]), ("REELS", "https://img/a.mp4"))

    def test_account_must_be_unambiguous(self):
        two = {"data": [{"id": "1", "username": "sirket"}, {"id": "2", "username": "haber"}]}
        with mock.patch.object(instagram, "call", return_value=two):
            with self.assertRaises(instagram.InstagramError):
                instagram.account("t")
            self.assertEqual(instagram.account("t", "@Haber")["id"], "2")

    def test_failed_publish_is_not_retried(self):
        self.prepare([make("a", "A")], [draft(0)])
        with mock.patch.object(instagram, "publish", side_effect=instagram.InstagramError("x")) as p:
            with self.assertRaises(instagram.InstagramError):
                bot.publish()
            bot.publish()
        self.assertEqual(p.call_count, 1)


if __name__ == "__main__":
    unittest.main()
