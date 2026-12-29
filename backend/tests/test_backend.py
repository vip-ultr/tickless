"""Tests for URL validation and live extraction."""
import os as _os

import pytest

from validation import normalize_and_validate
from extractor import (
    _pick_best_audio,
    _pick_best_video,
    _pick_h264_pair,
    download_media,
    extract,
    ExtractionError,
)

LIVE_URL = "https://www.tiktok.com/@scout2015/video/6718335390845095173"


def test_rejects_empty():
    with pytest.raises(ValueError):
        normalize_and_validate("")


def test_rejects_non_tiktok():
    with pytest.raises(ValueError):
        normalize_and_validate("https://facebook.com/watch/?v=1")


def test_rejects_too_long():
    with pytest.raises(ValueError):
        normalize_and_validate("https://tiktok.com/" + "a" * 600)


def test_accepts_full_link():
    url, platform = normalize_and_validate(LIVE_URL)
    assert url == LIVE_URL
    assert platform == "tiktok"


def test_accepts_short_link_and_adds_scheme():
    url, platform = normalize_and_validate("vm.tiktok.com/ZMabc123/")
    assert url.startswith("https://vm.tiktok.com/")
    assert platform == "tiktok"


def test_detects_instagram():
    for raw in (
        "https://www.instagram.com/reel/Cabc123xyz/",
        "instagram.com/p/Cabc123xyz/",
        "https://instagr.am/reel/Cabc123xyz/",
        "https://m.instagram.com/reels/Cabc123xyz/",
    ):
        url, platform = normalize_and_validate(raw)
        assert platform == "instagram", raw
        assert url.startswith("https://")


def test_detects_youtube():
    for raw in (
        "https://www.youtube.com/watch?v=abc123",
        "https://youtu.be/abc123",
        "https://m.youtube.com/watch?v=abc123",
        "https://music.youtube.com/watch?v=abc123",
    ):
        url, platform = normalize_and_validate(raw)
        assert platform == "youtube", raw
        assert url.startswith("https://")


def test_rejects_unsupported_hosts():
    for raw in (
        "https://facebook.com/watch/?v=1",
        "https://x.com/user/status/1",
        "https://nottiktok.com/video/1",
        "https://tiktok.com.evil.com/video/1",
    ):
        with pytest.raises(ValueError):
            normalize_and_validate(raw)


@pytest.mark.live
def test_live_extraction():
    """Real extraction. Doubles as the yt-dlp health check. Needs network."""
    data = extract(LIVE_URL)
    assert data["video_url"]
    assert data["author"] == "scout2015"
    assert data["duration"] == 10


def test_pick_best_video_handles_dash_separate_streams():
    """YouTube from datacenter IPs often has no combined format: extract()
    must still pick the best video-only stream and the best audio stream."""
    info = {
        "formats": [
            {"format_id": "video_only", "url": "https://cdn/v.mp4",
             "vcodec": "avc1", "acodec": "none", "height": 1080, "tbr": 4000},
            {"format_id": "audio_only", "url": "https://cdn/a.m4a",
             "vcodec": "none", "acodec": "mp4a", "abr": 128, "tbr": 128},
            {"format_id": "combined", "url": "https://cdn/c.mp4",
             "vcodec": "avc1", "acodec": "mp4a", "height": 720, "tbr": 2000},
        ]
    }
    # A combined stream wins even at a lower resolution.
    assert _pick_best_video(info)["format_id"] == "combined"
    assert _pick_best_audio(info)["format_id"] == "audio_only"


def test_pick_best_video_prefers_video_only_when_no_combined():
    info = {
        "formats": [
            {"format_id": "video_1080", "url": "https://cdn/v1080.mp4",
             "vcodec": "avc1", "acodec": "none", "height": 1080, "tbr": 4000},
            {"format_id": "video_720", "url": "https://cdn/v720.mp4",
             "vcodec": "avc1", "acodec": "none", "height": 720, "tbr": 2000},
            {"format_id": "audio", "url": "https://cdn/a.m4a",
             "vcodec": "none", "acodec": "mp4a", "abr": 128, "tbr": 128},
        ]
    }
    assert _pick_best_video(info)["format_id"] == "video_1080"
    assert _pick_best_audio(info)["format_id"] == "audio"


def test_pick_h264_pair_prefers_avc1_and_m4a():
    """extract() reports the resolution of the H.264/AAC file download_media
    fetches, not a higher-res AV1-only stream."""
    info = {"formats": [
        {"format_id": "av1_2160", "url": "https://cdn/av1.mp4",
         "vcodec": "av01", "acodec": "none", "height": 2160, "tbr": 8000},
        {"format_id": "avc1_1080", "url": "https://cdn/avc1.mp4",
         "vcodec": "avc1", "acodec": "none", "height": 1080, "tbr": 5000},
        {"format_id": "opus", "url": "https://cdn/opus.webm",
         "vcodec": "none", "acodec": "opus", "ext": "webm", "abr": 160, "tbr": 160},
        {"format_id": "m4a", "url": "https://cdn/audio.m4a",
         "vcodec": "none", "acodec": "mp4a", "ext": "m4a", "abr": 128, "tbr": 128},
    ]}
    video, audio = _pick_h264_pair(info)
    assert video["format_id"] == "avc1_1080"
    assert audio["format_id"] == "m4a"


def test_pick_h264_pair_returns_none_without_avc1():
    info = {"formats": [
        {"format_id": "av1_2160", "url": "https://cdn/av1.mp4",
         "vcodec": "av01", "acodec": "none", "height": 2160, "tbr": 8000},
    ]}
    assert _pick_h264_pair(info) == (None, None)


def test_download_media_returns_path_on_success(monkeypatch, tmp_path):
    """Regression: the success path was accidentally indented under the
    raise, so a good download returned None instead of (path, title, uploader)."""
    import types

    import extractor as extractor_mod

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            assert download is True
            return {"id": "abc123", "title": "Test video", "uploader": "Test Uploader"}

        def prepare_filename(self, info):
            return str(tmp_path / "abc123.mp4")

    monkeypatch.setattr(
        extractor_mod, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL)
    )
    path, title, uploader = download_media(
        "https://youtu.be/abc123", str(tmp_path), "video"
    )
    assert path == str(tmp_path / "abc123.mp4")
    assert title == "Test video"
    assert uploader == "Test Uploader"


def test_extractor_module_guard_restores_after_ytdlp_rebind():
    """yt-dlp's POT plugin loader rebinds sys.modules['extractor'] to
    ytdlp_plugins.extractor after an extraction (reproduced live: it breaks
    /api/health/config with ImportError). The guard must restore the local
    module around yt-dlp work, including when the rebind happens mid-call."""
    import sys
    import types

    import extractor as ext

    # Simulate yt-dlp's plugin loader rebinding sys.modules["extractor"] to
    # the installed ytdlp_plugins.extractor shim after an extraction.
    plugin = types.ModuleType("ytdlp_plugins.extractor")
    sys.modules["ytdlp_plugins.extractor"] = plugin
    sys.modules["extractor"] = plugin
    assert sys.modules["extractor"] is not ext._LOCAL_EXTRACTOR

    @ext._protect_extractor_module
    def _simulate_ytdlp_call():
        # What yt-dlp's plugin loader does after a extraction.
        sys.modules["extractor"] = plugin
        raise RuntimeError("simulate rebind")

    with pytest.raises(RuntimeError):
        _simulate_ytdlp_call()
    assert sys.modules["extractor"] is ext._LOCAL_EXTRACTOR
    from extractor import YOUTUBE_COOKIE  # noqa: F401


# ---- download filename builder ----
from main import build_download_filename


def test_filename_basic():
    utf8, ascii_ = build_download_filename(
        "Scramble up ur name & I'll try to guess it", "Scout", "mp4"
    )
    # Caption portion is capped at 40 chars total (uploader + caption), then
    # " - Tickless" appended. The exact truncation point depends on the
    # uploader prefix length, so assert the shape, not the exact cut.
    assert utf8.startswith("Scout - Scramble up ur name")
    assert utf8.endswith(" - Tickless.mp4")
    assert len(utf8) <= 40 + len(" - Tickless.mp4")
    assert ascii_ == utf8  # already ascii


def test_filename_strips_hashtags_and_forbidden_chars():
    utf8, _ = build_download_filename('cool video #fyp #viral <>:"/\\|?*', "user", "mp4")
    assert "#" not in utf8
    for ch in '<>:"/\\|?*':
        assert ch not in utf8
    assert utf8.startswith("user - cool video")
    assert utf8.endswith(" - Tickless.mp4")


def test_filename_empty_title_falls_back():
    utf8, _ = build_download_filename("", "", "mp4")
    assert utf8 == "tiktok video - Tickless.mp4"
    utf8a, _ = build_download_filename("#onlyhashtags #fyp", "", "mp3")
    assert utf8a == "tiktok audio - Tickless.mp3"


def test_filename_empty_title_falls_back_for_youtube():
    utf8v, _ = build_download_filename("", "", "mp4", platform="youtube")
    assert utf8v == "youtube video - Tickless.mp4"
    utf8a, _ = build_download_filename("", "", "mp3", platform="youtube")
    assert utf8a == "youtube audio - Tickless.mp3"


def test_filename_unicode_gets_ascii_fallback():
    utf8, ascii_ = build_download_filename("café vidéo 日本語", "ユーザー", "mp4")
    # Caption portion capped at 40 chars, then " - Tickless" appended.
    assert utf8.startswith("ユーザー - café vidéo 日本語")
    assert utf8.endswith(" - Tickless.mp4")
    assert ascii_.isascii()
    assert ascii_.endswith("Tickless.mp4")


def test_filename_length_capped():
    utf8, _ = build_download_filename("x" * 300, "verylonguploader", "mp4")
    stem = utf8.rsplit(".", 1)[0]
    assert len(stem) <= 40 + len(" - Tickless")


def test_filename_gallery_index_survives_long_caption():
    # Regression: the per-gallery _N suffix must be appended AFTER the caption
    # cap, so multi-image posts get unique filenames even with long captions.
    long_caption = "Mutlu pazarlar pazar modunuz hangisi 1,2,…12? Photo credit @byhake & @numanuk #pazarkeyfi"
    base, _ = build_download_filename(long_caption, "hergun1yer", "jpg", index=0)
    second, _ = build_download_filename(long_caption, "hergun1yer", "jpg", index=1)
    assert base != second
    assert base.endswith("_1 - Tickless.jpg")
    assert second.endswith("_2 - Tickless.jpg")
    # Index suffix is not truncated away by the 40-char caption cap.
    assert "_1" in base and "_2" in second


def test_filename_uses_raw_title_and_platform():
    """YouTube must get the same convention as TikTok/Instagram:
    <uploader> - <title> - Tickless.ext, with the platform-specific empty
    title fallback. Regression: /api/download used a 'tickless-download'
    placeholder and no platform, so YouTube fell back to 'tiktok video'."""
    assert (
        build_download_filename("", "", "mp4", platform="youtube")[0]
        == "youtube video - Tickless.mp4"
    )
    assert (
        build_download_filename("", "", "mp3", platform="instagram")[0]
        == "instagram audio - Tickless.mp3"
    )
    assert (
        build_download_filename("cool #fyp", "someone", "mp4", index=2)[0]
        == "someone - cool_3 - Tickless.mp4"
    )


def test_api_download_filename_uses_platform_and_raw_title(client, monkeypatch, tmp_path):
    """End-to-end wiring: /api/download must pass the raw title and detected
    platform, not a placeholder/'tiktok' default."""
    import main as main_mod

    src = tmp_path / "source.mp4"
    src.write_bytes(b"x")

    def fake_download_media(url, dest_dir, kind="video"):
        return str(src), "", ""

    monkeypatch.setattr(main_mod, "download_media", fake_download_media)
    key = _os.getenv("TICKLESS_API_KEY", "")
    headers = {"X-Tickless-Key": key} if key else {}
    r = client.get(
        "/api/download",
        params={"url": "https://youtu.be/abc123", "kind": "video"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert "youtube video - Tickless.mp4" in r.headers["content-disposition"]


def test_api_extract_falls_back_to_cobalt_on_youtube_failure(client, monkeypatch):
    """When yt-dlp/POT can't extract a YouTube URL, /api/extract must try
    Cobalt and return its media instead of 502."""
    import main as main_mod

    def boom(url):
        raise ExtractionError("extract_failed")

    def cobalt(url):
        return {"video_url": "https://cdn/cobalt.mp4", "audio_url": None,
                "title": "Cobalt Video", "author": "Cobalt Up", "duration": 10,
                "thumbnail": None, "width": None, "height": None,
                "platform": "youtube", "gallery": [], "gallery_types": [],
                "photo_urls": []}

    monkeypatch.setattr(main_mod, "extract", boom)
    monkeypatch.setattr(main_mod, "cobalt_extract", cobalt)
    key = _os.getenv("TICKLESS_API_KEY", "")
    headers = {"X-Tickless-Key": key} if key else {}
    r = client.post("/api/extract", json={"url": "https://youtu.be/abc123"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["video_url"] == "https://cdn/cobalt.mp4"
    assert r.json()["platform"] == "youtube"


def test_api_download_falls_back_to_cobalt_on_youtube_failure(client, monkeypatch, tmp_path):
    """When yt-dlp can't download a YouTube URL, /api/download must fall back
    to Cobalt and stream the file."""
    import main as main_mod

    def boom(url, dest_dir, kind="video"):
        raise ExtractionError("extract_failed")

    async def fake_cobalt(clean, dest_dir, gallery_index, noun):
        p = tmp_path / "cobalt.mp4"
        p.write_bytes(b"x")
        return str(p), "Cobalt Video", "Cobalt Up"

    monkeypatch.setattr(main_mod, "download_media", boom)
    monkeypatch.setattr(main_mod, "_cobalt_media_file", fake_cobalt)
    key = _os.getenv("TICKLESS_API_KEY", "")
    headers = {"X-Tickless-Key": key} if key else {}
    r = client.get("/api/download",
                   params={"url": "https://youtu.be/abc123", "kind": "video"},
                   headers=headers)
    assert r.status_code == 200, r.text
    assert "Cobalt Video" in r.headers["content-disposition"]
    assert r.content == b"x"


def test_health_youtube_reports_cobalt_degraded(client, monkeypatch):
    """The YouTube health probe must report a Cobalt fallback as degraded, not
    a hard failure, and surface the POT/plugin flags."""
    import main as main_mod

    def boom(url):
        raise ExtractionError("extract_failed")

    def cobalt(url):
        return {"video_url": "https://cdn/cobalt.mp4", "photo_urls": []}

    monkeypatch.setattr(main_mod, "extract", boom)
    monkeypatch.setattr(main_mod, "cobalt_extract", cobalt)
    r = client.get("/api/health/youtube")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok_degraded"
    assert body["yt_dlp"] is False
    assert body["cobalt"] is True
    assert "pot_plugin_patched" in body


def test_health_youtube_debug_reports_variant_matrix(client, monkeypatch):
    """?debug=1 tries several player-client/POT combinations so a live deploy
    can distinguish a broken POT token path from an IP YouTube blocks."""
    import main as main_mod

    def fake_probe(url, client, use_pot, force_ipv4=False):
        ok = bool(force_ipv4 and use_pot and client is None)
        return {"ok": ok, "title": "IPv4 Works" if ok else None, "has_video": ok,
                "error": None if ok else "ExtractionError: simulated failure"}

    monkeypatch.setattr(main_mod, "probe_extract", fake_probe)
    r = client.get("/api/health/youtube", params={"debug": "1"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    by_name = {v["name"]: v for v in body["variants"]}
    assert by_name["default+pot"]["ok"] is False
    assert by_name["default-no-pot"]["ok"] is False
    assert by_name["default+pot-ipv4"]["ok"] is True
    assert "yt_dlp_version" in body and "node_version" in body


def test_health_youtube_slow_reports_network_and_probe(client, monkeypatch):
    """?slow=1 adds raw host reachability plus longer-timeout yt-dlp probes
    (including an IPv4 variant), so a slow/unreachable YouTube egress or an
    IPv6-specific problem is distinguishable from a bot wall."""
    import main as main_mod

    async def fake_slow():
        return ([{"url": "https://www.youtube.com/robots.txt", "ok": True, "status": 200}],
                {"ok": True, "title": "Slow Works", "has_video": True},
                {"ok": False, "error": "simulated ipv4 failure"},
                {"ok": False, "error": "simulated no-pot ipv4 failure"})

    monkeypatch.setattr(main_mod, "_slow_probes", fake_slow)
    r = client.get("/api/health/youtube", params={"slow": "1"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["yt_dlp"]["ok"] is True
    assert len(body["variants"]) == 3
    assert body["variants"][1]["ok"] is False


def test_health_youtube_verbose_returns_logs(client, monkeypatch):
    """?verbose=1 surfaces yt-dlp's log so a live deploy can show whether the
    POT plugin loaded and what YouTube answered."""
    import main as main_mod

    monkeypatch.setattr(
        main_mod,
        "probe_extract_verbose",
        lambda url: {"ok": False, "error": "simulated", "logs": ["[youtube] simulated line"]},
    )
    r = client.get("/api/health/youtube", params={"verbose": "1"})
    assert r.status_code == 503, r.text
    body = r.json()
    assert body["status"] == "broken"
    assert body["yt_dlp"]["logs"] == ["[youtube] simulated line"]


def test_cors_exposes_content_disposition():
    """Regression: "Download all" reads the filename via fetch(), which is
    subject to CORS.

    `allow_headers` only covers the REQUEST direction. Without
    Access-Control-Expose-Headers the browser hides Content-Disposition from
    JavaScript, so Downloader.downloadAll() silently fell back to
    `tickless_<entire caption>_N` with no extension -- photos and videos then
    both landed on disk as an unknown "file". The single-item Download button
    was never affected, because a plain browser navigation is not subject to
    CORS, which is exactly why the two paths disagreed.
    """
    from starlette.testclient import TestClient

    from main import ALLOWED_ORIGINS, app

    origin = ALLOWED_ORIGINS[0]
    with TestClient(app) as client:
        res = client.get("/api/health", headers={"Origin": origin})

    # If CORS did not apply at all, the assertion below would be vacuous.
    assert res.headers.get("access-control-allow-origin") in (origin, "*"), dict(
        res.headers
    )

    exposed = res.headers.get("access-control-expose-headers", "")
    assert "content-disposition" in exposed.lower(), (
        "Content-Disposition is not exposed to fetch(); "
        f"got Access-Control-Expose-Headers={exposed!r}"
    )


# ---- ad cancellation ----
def test_ad_cancel_is_scoped_to_the_page_load(monkeypatch):
    """Cancelling hides ads for this page load only -- never past a reload.

    The product rule is that refreshing brings the ads back: the client mints a
    fresh token on every load, so a later page load must get its ads back even
    though the previous one cancelled them.
    """
    import ads as ads_mod
    from starlette.testclient import TestClient

    from main import app

    class _Q:
        def eq(self, *_args, **_kw):
            return self

        def execute(self):
            class _Result:
                data = [{"id": "ad-1", "slot": "leaderboard"}]

            return _Result()

    class _Table:
        def select(self, *_args, **_kw):
            return _Q()

    class _FakeSupabase:
        def table(self, _name):
            return _Table()

    # The suite runs without Supabase configured, which would make every
    # assertion below vacuously true ([] == []).
    monkeypatch.setattr(ads_mod, "_sb", lambda: _FakeSupabase())
    ads_mod._dismissed.clear()

    with TestClient(app) as client:
        # Nothing cancelled yet: ads are served with and without a token.
        assert len(client.get("/api/ads?slot=leaderboard").json()) == 1
        assert (
            len(client.get("/api/ads?slot=leaderboard&session=load-1").json()) == 1
        )

        res = client.post("/api/ads/dismiss", json={"session": "load-1"})
        assert res.status_code == 200
        assert res.json()["ok"] is True

        # Same token, same page load: cancelled.
        assert client.get("/api/ads?slot=leaderboard&session=load-1").json() == []
        # A reload mints a fresh token, so the ad is back.
        assert (
            len(client.get("/api/ads?slot=leaderboard&session=load-2").json()) == 1
        )
        # Callers that send no token are unaffected.
        assert len(client.get("/api/ads?slot=leaderboard").json()) == 1

    ads_mod._dismissed.clear()


def test_ad_catalogue_is_cached_until_an_admin_changes_it(monkeypatch):
    """The active-ad list is read from Supabase once, not once per request.

    A page renders two or three slots and this endpoint sits on every view, so
    re-running the query each time is pure cost -- and until now it was also
    being run on the event loop, where it stalled every other request for its
    duration. Admin mutations must still bust it immediately, or publishing an
    ad would take a minute to appear.
    """
    import ads as ads_mod
    from starlette.testclient import TestClient

    from main import app

    hits = {"n": 0}

    class _Q:
        def eq(self, *_args, **_kw):
            return self

        def execute(self):
            hits["n"] += 1

            class _Result:
                data = [{"id": "ad-1", "slot": "leaderboard"}]

            return _Result()

    class _Table:
        def select(self, *_args, **_kw):
            return _Q()

    class _FakeSupabase:
        def table(self, _name):
            return _Table()

    monkeypatch.setattr(ads_mod, "_sb", lambda: _FakeSupabase())
    ads_mod._dismissed.clear()

    with TestClient(app) as client:
        # The lifespan must not have quietly warmed (or bypassed) the cache.
        ads_mod._invalidate_ads()
        hits["n"] = 0

        # Two slots asked for separately: one read, served from memory after.
        assert len(client.get("/api/ads?slot=leaderboard").json()) == 1
        assert client.get("/api/ads?slot=in_content").json() == []
        assert hits["n"] == 1

        # Further reads -- including the unfiltered call the frontend now makes
        # so it can split one response across every slot -- stay in memory.
        client.get("/api/ads")
        client.get("/api/ads?slot=result")
        assert hits["n"] == 1

        # An admin change must be visible straight away, not after the TTL.
        ads_mod._invalidate_ads()
        assert len(client.get("/api/ads").json()) == 1
        assert hits["n"] == 2

    ads_mod._dismissed.clear()


def test_ad_campaign_windows_are_read():
    """`starts_at`/`ends_at` finally decide whether an ad is served.

    Both columns have existed in the schema and the create endpoint since the
    ad system shipped, but nothing ever read them -- so a campaign booked for
    two weeks would have kept serving indefinitely, which is a refund waiting
    to happen. The window is asserted here against an explicit clock rather
    than `now`, so the test cannot rot as the dates pass.
    """
    from datetime import datetime, timezone

    import ads as ads_mod

    def at(*args):
        return datetime(*args, tzinfo=timezone.utc)

    # A bare end date runs through the whole of that day (UTC), which is what
    # "1-7 Oct" means to whoever bought it. Without the day being rolled over
    # the campaign would switch off at midnight before the 7th began.
    assert ads_mod._parse_ts("2026-10-07", end=True) == at(2026, 10, 8)
    # An explicit time is taken literally.
    assert ads_mod._parse_ts("2026-10-07T18:00:00+00:00", end=True) == at(2026, 10, 7, 18)
    assert ads_mod._parse_ts("") is None
    assert ads_mod._parse_ts("not-a-date") is None

    # No window at all: a house ad, open-ended, always served.
    assert ads_mod._within_flight({"starts_at": None, "ends_at": None}, at(2026, 10, 5)) is True
    # Unparseable stamps must not silently vanish a paid campaign.
    assert ads_mod._within_flight({"starts_at": "soon", "ends_at": ""}, at(2026, 10, 5)) is True

    # Not started yet, then running once the start is reached.
    upcoming = {"starts_at": "2026-11-01", "ends_at": None}
    assert ads_mod._within_flight(upcoming, at(2026, 10, 5)) is False
    assert ads_mod._within_flight(upcoming, at(2026, 11, 1)) is True

    # Bare end date: still live on the day, gone the moment after.
    ending = {"starts_at": None, "ends_at": "2026-10-07"}
    assert ads_mod._within_flight(ending, at(2026, 10, 7, 23, 59)) is True
    assert ads_mod._within_flight(ending, at(2026, 10, 8, 0, 0)) is False

    # Explicit end time: exclusive, exactly as written.
    stamped = {"starts_at": None, "ends_at": "2026-10-07T18:00:00+00:00"}
    assert ads_mod._within_flight(stamped, at(2026, 10, 7, 17, 59)) is True
    assert ads_mod._within_flight(stamped, at(2026, 10, 7, 18, 0)) is False


def test_ad_serving_applies_the_campaign_window(monkeypatch):
    """The window is enforced on the path that actually serves ads, not just
    in the helper -- an out-of-window row must never reach a page."""
    import ads as ads_mod
    from starlette.testclient import TestClient

    from main import app

    rows = [
        {"id": "house", "slot": "leaderboard", "starts_at": None, "ends_at": None},
        {"id": "running", "slot": "in_content", "starts_at": "2000-01-01", "ends_at": "2099-01-01"},
        {"id": "future", "slot": "in_content", "starts_at": "2099-01-01", "ends_at": None},
        {"id": "over", "slot": "in_content", "starts_at": None, "ends_at": "2000-01-01"},
    ]

    class _Q:
        def eq(self, *_args, **_kw):
            return self

        def execute(self):
            class _Result:
                data = rows

            return _Result()

    class _Table:
        def select(self, *_args, **_kw):
            return _Q()

    class _FakeSupabase:
        def table(self, _name):
            return _Table()

    monkeypatch.setattr(ads_mod, "_sb", lambda: _FakeSupabase())
    ads_mod._dismissed.clear()

    with TestClient(app) as client:
        ads_mod._invalidate_ads()
        served = {r["id"] for r in client.get("/api/ads").json()}

    ads_mod._dismissed.clear()
    assert served == {"house", "running"}


def test_ad_cancel_requires_a_token():
    import ads as ads_mod
    from starlette.testclient import TestClient

    from main import app

    ads_mod._dismissed.clear()
    with TestClient(app) as client:
        # Blank/whitespace is rejected rather than silently keying on "".
        assert client.post("/api/ads/dismiss", json={"session": "   "}).status_code == 400
        # Missing field never reaches the handler.
        assert client.post("/api/ads/dismiss", json={}).status_code == 422
        # The stored token is capped, so a huge body cannot balloon the map.
        client.post("/api/ads/dismiss", json={"session": "x" * 500})
        assert all(len(sid) <= 64 for sid in ads_mod._dismissed)
    ads_mod._dismissed.clear()


def test_ad_cancel_expires_instead_of_persisting():
    """A cancellation must lapse: it is per-page-view state, not a permanent opt-out."""
    import time as _time

    import ads as ads_mod
    from starlette.testclient import TestClient

    from main import app

    ads_mod._dismissed.clear()
    with TestClient(app) as client:
        client.post("/api/ads/dismiss", json={"session": "load-1"})
        assert ads_mod._is_dismissed("load-1") is True

        # Simulate the record outliving the page load that created it.
        ads_mod._dismissed["load-1"] = _time.time() - 1
        assert ads_mod._is_dismissed("load-1") is False
        # Expiry also evicts, so the map does not grow unbounded.
        assert "load-1" not in ads_mod._dismissed
    ads_mod._dismissed.clear()


def test_ad_cancel_store_stays_bounded():
    """The map is unauthenticated, so it must cap itself against a flood."""
    import time as _time

    import ads as ads_mod

    ads_mod._dismissed.clear()
    now = _time.time()
    for i in range(ads_mod._DISMISS_MAX + 50):
        ads_mod._dismissed[f"load-{i}"] = now + ads_mod._DISMISS_TTL
    ads_mod._prune_dismissals(now)
    assert len(ads_mod._dismissed) <= ads_mod._DISMISS_MAX
    ads_mod._dismissed.clear()


# ---- visit analytics ----
from analytics import visitor_hash


def test_visitor_hash_stable_within_day():
    assert visitor_hash("1.2.3.4") == visitor_hash("1.2.3.4")


def test_visitor_hash_differs_per_ip():
    assert visitor_hash("1.2.3.4") != visitor_hash("5.6.7.8")


def test_visitor_hash_no_raw_ip():
    h = visitor_hash("203.0.113.77")
    assert "203" not in h or "203.0.113.77" not in h
    assert len(h) == 32


# ---- instagram ----
def test_ig_blocked_maps_to_clean_error():
    """Without IG_SESSIONID, IG extraction must fail with ig_blocked, not a raw 500."""
    if _os.getenv("IG_SESSIONID"):
        pytest.skip("IG session configured; blocked-path not applicable")
    with pytest.raises(ExtractionError) as exc:
        extract("https://www.instagram.com/reel/C-5oXanSnQY/")
    assert exc.value.code in ("ig_blocked", "unavailable", "extract_failed")


def test_youtube_bot_wall_fallback_present_in_code():
    """YouTube bot-wall fallback should exist in extractor.py without real network."""
    src = open(_os.path.join(_os.path.dirname(__file__), "..", "extractor.py"), encoding="utf-8").read()
    assert "_yt_browser_fallback_opts" in src
    assert '_is_youtube_url(url) and "not a bot" in msg' in src
    assert "YOUTUBE_COOKIE" in src


def test_cobalt_picker_multi_item_photo_and_video(monkeypatch, tmp_path):
    """Instagram carousel and photo-only posts should surface all URLs."""

    def fake_urlopen(req, timeout=None):
        import json
        from urllib.request import Request
        # The cold-start warmup probes with a plain URL string (no .data),
        # while the real extraction passes a Request with a JSON body.
        # Answer the warmup probe as "awake" so the test exercises the
        # extraction path rather than the spin-down path.
        data = getattr(req, "data", None)
        body = json.loads(data.decode()) if data else {}
        url = body.get("url", "")
        if "DbEgdzMDK4g" in url:
            payload = {
                "status": "picker",
                "picker": [
                    {
                        "type": "video",
                        "url": "https://example.com/v1.mp4",
                        "thumb": "https://example.com/t1.jpg",
                        "width": 1080,
                        "height": 1920,
                    },
                    {
                        "type": "video",
                        "url": "https://example.com/v2.mp4",
                        "thumb": "https://example.com/t2.jpg",
                    },
                    {
                        "type": "photo",
                        "url": "https://example.com/p1.jpg",
                        "thumb": "https://example.com/tp1.jpg",
                    },
                    {
                        "type": "photo",
                        "url": "https://example.com/p2.jpg",
                    },
                ],
            }
        elif "DbRkanLiFzI" in url:
            payload = {
                "status": "picker",
                "picker": [
                    {
                        "type": "photo",
                        "url": "https://example.com/pa.jpg",
                        "thumb": "https://example.com/ta.jpg",
                    }
                ],
            }
        else:
            payload = {
                "status": "error",
                "error": {"code": "invalid-url"},
            }

        class FakeResp:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        return FakeResp()

    import cobalt_client as _cc
    monkeypatch.setenv("COBALT_URL", "https://tickless-cobalt.onrender.com")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    import importlib
    importlib.reload(_cc)

    multi = _cc.cobalt_extract(
        "https://www.instagram.com/p/DbEgdzMDK4g/?img_index=2&igsh=MXR6NTR3Y25jdTdicw=="
    )
    assert multi["video_url"].endswith("v1.mp4"), multi
    assert multi["photo_urls"] == [
        "https://example.com/p1.jpg",
        "https://example.com/p2.jpg",
    ], multi
    assert multi["gallery"] == [
        "https://example.com/v1.mp4",
        "https://example.com/v2.mp4",
        "https://example.com/p1.jpg",
        "https://example.com/p2.jpg",
    ], multi
    assert multi["gallery_types"] == ["video", "video", "photo", "photo"], multi
    assert multi["thumbnail"] == "https://example.com/t1.jpg", multi

    photo_only = _cc.cobalt_extract(
        "https://www.instagram.com/p/DbRkanLiFzI/?img_index=1&igsh=MWExNTRiM29yenc0dQ=="
    )
    assert photo_only["video_url"] is None, photo_only
    assert photo_only["photo_urls"] == ["https://example.com/pa.jpg"], photo_only
    assert photo_only["thumbnail"] == "https://example.com/ta.jpg", photo_only


def test_cobalt_single_instagram_photo_redirect_is_proxyable(monkeypatch):
    """A single-image Instagram post returns a `redirect` with a PUBLIC image
    CDN url (not Cobalt's loopback tunnel). Tickless proxies it through the
    backend, so it must surface as a photo with no video_url and must NOT be a
    127.0.0.1 loopback url the browser/backend can't reach."""

    def fake_urlopen(req, timeout=None):
        import json
        from urllib.request import Request
        data = getattr(req, "data", None)
        body = json.loads(data.decode()) if data else {}
        url = body.get("url", "")
        if "DcY2PLORchJ" in url:
            payload = {
                "status": "redirect",
                "url": "https://instagram.fna.fbcdn.net/v/t51.82787-15/photo_n.jpg?oh=abc",
                "filename": "instagram_DcY2PLORchJ.jpg",
                "title": "My single beach photo",
                "author": "someuser",
                "thumbnail": "https://instagram.fna.fbcdn.net/v/cover.jpg",
            }
        else:
            payload = {"status": "error", "error": {"code": "invalid-url"}}

        class FakeResp:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        return FakeResp()

    import cobalt_client as _cc
    monkeypatch.setenv("COBALT_URL", "https://tickless-cobalt.onrender.com")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    import importlib
    importlib.reload(_cc)

    single = _cc.cobalt_extract(
        "https://www.instagram.com/p/DcY2PLORchJ/?igsi=MWRoNWllMG5wNzRuZQ=="
    )
    assert single["video_url"] is None, single
    assert single["photo_urls"] == [
        "https://instagram.fna.fbcdn.net/v/t51.82787-15/photo_n.jpg?oh=abc"
    ], single
    assert single["gallery_types"] == ["photo"], single
    assert single["title"] == "My single beach photo", single
    assert single["author"] == "someuser", single
    # Must be a public url the backend can proxy, NOT a loopback tunnel.
    assert "127.0.0.1" not in single["photo_urls"][0], single
    assert "localhost" not in single["photo_urls"][0], single


def test_ig_single_image_embed_markup_fallback(tmp_path):
    """Regression for single-image Instagram posts.

    Instagram's embed page returns `contextJSON: null` for static images, so
    every structured stage of Cobalt's cascade comes back empty even though the
    file is right there in the markup as <img class="EmbeddedMediaImage">.
    parseEmbedMarkup() scrapes it — and must REFUSE anything else (sidecars
    and reels already have working paths that must not be hijacked).

    Runs offline against a real embed page saved in backend/fixtures/.
    """
    import json
    import re
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("node not available")

    here = Path(__file__).parent
    helper = here.parent / "ig_embed_parse.mjs"

    def parse(html: str, post_id: str = "DdnQSuFtdet") -> dict | None:
        """Run one embed page through the sidecar's parser."""
        f = tmp_path / "embed.html"
        f.write_text(html)
        out = subprocess.run(
            ["node", str(helper), str(f), post_id],
            capture_output=True, text=True, timeout=60,
            # cobalt/api owns the package.json that scopes the vendored ESM
            # tree; backend/ has none, and node refuses to resolve it without
            # a package root.
            cwd=here.parent / "cobalt" / "api",
        )
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)

    fixtures = here / "fixtures"
    single = (fixtures / "instagram_embed_single_image.html").read_text()

    # 1. the single-image post that used to fail
    node = parse(single)
    assert node is not None, "single-image embed markup must yield a node"
    assert node["shortcode"] == "DdnQSuFtdet"
    assert node["id"] == "3992231249869920173"
    assert node["owner"]["id"] == "59967770359"
    assert node["owner"]["username"] == "soy_melnynsport"
    assert node["is_video"] is False
    assert node["display_url"].startswith("https://")
    assert "cdninstagram" in node["display_url"]
    # markup carries "&amp;" separators; they must be decoded
    assert "&amp;" not in node["display_url"]
    caption = node["edge_media_to_caption"]["edges"][0]["node"]["text"]
    assert "Qloq" in caption, caption

    # 2. a sidecar must be refused — it is served through contextJSON already
    sidecar = (fixtures / "instagram_embed_sidecar.html").read_text()
    assert parse(sidecar, "DduBwAMDPgS") is None

    # 3a. no <img class="EmbeddedMediaImage"> -> nothing to offer
    no_img = re.sub(r"<img\b[^>]*EmbeddedMediaImage[^>]*>", "", single, count=1)
    assert "EmbeddedMediaImage" not in no_img
    assert parse(no_img) is None

    # 3b. a video post must be refused (markup only exposes a poster frame)
    video = single.replace('data-media-type="GraphImage"', 'data-media-type="GraphVideo"')
    assert "GraphVideo" in video
    assert parse(video) is None

    # 3c. reel-style page with no <div class="Embed"> at all must be refused
    assert parse("<html><body>reel page</body></html>") is None


def test_ig_main_page_inline_media(tmp_path):
    """Regression for reels Instagram only serves on the main post page.

    For some reels the oembed/mobile api answers 403 and the embed page answers
    200 with `contextJSON: null`, so every structured stage came back empty
    even though the logged-out web client plays the clip. The main page ships
    the media inline as `xig_polaris_media` inside an `application/json`
    script block — but only when requested with a full desktop-browser header
    set; a bare request gets the generic error page instead.

    Runs offline against the real inline script block captured from the
    affected reel, and against synthetic gated/ungated payloads.
    """
    import json
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("node not available")

    here = Path(__file__).parent
    helper = here.parent / "ig_main_parse.mjs"

    def parse(html: str) -> dict | None:
        f = tmp_path / "main.html"
        f.write_text(html)
        out = subprocess.run(
            ["node", str(helper), str(f)],
            capture_output=True, text=True, timeout=60,
            # cobalt/api owns the package.json that scopes the vendored ESM
            # tree; backend/ has none, and node refuses to resolve it without
            # a package root.
            cwd=here.parent / "cobalt" / "api",
        )
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)

    fixture = here / "fixtures" / "instagram_main_inline_reel.html"
    if not fixture.exists():
        pytest.skip("instagram main-page fixture not present")

    # 1. the real reel that used to return fetch.empty
    node = parse(fixture.read_text())
    assert node is not None, "main-page inline payload must yield a media node"
    assert node["__typename"] == "XIGPolarisVideoMedia"
    assert node["code"] == "DHvcyq-t0RY"
    assert node["pk"] == "3598221254717817944"
    assert node["user"]["username"] == "th_ckc"
    assert "Cubarsí" in node["caption"]["text"]
    assert len(node["video_versions"]) >= 1
    assert node["video_versions"][0]["url"].startswith("https://")
    assert node["image_versions2"]["candidates"][0]["url"].startswith("https://")

    # 2. media can also sit directly on `xig_polaris_media` (no gate wrapper)
    direct = {
        "__typename": "XIGPolarisImageMedia",
        "code": "Direct123",
        "image_versions2": {"candidates": [{"url": "https://example.com/a.jpg"}]},
    }
    block = json.dumps({"require": [{"xig_polaris_media": direct}]})
    html = f'<script type="application/json" data-sjs>{block}</script>'
    direct_node = parse(html)
    assert direct_node is not None
    assert direct_node["code"] == "Direct123"

    # 3. a gated post exposes no file: the wrapper is null, only the ruling
    gated = {
        "xig_polaris_media": {
            "__typename": "XIGPolarisVideoMedia",
            "code": "Gated123",
            "if_not_gated_logged_out": None,
            "gating_ruling": "age",
        }
    }
    gated_html = (
        f'<script type="application/json" data-sjs>{json.dumps(gated)}</script>'
    )
    assert parse(gated_html) is None

    # 4. Instagram's generic error page has no inline payload at all
    assert parse("<html><body>PolarisErrorRoot</body></html>") is None


@pytest.mark.live
def test_live_instagram_extraction():
    """Only runs when an IG session cookie is configured."""
    if not _os.getenv("IG_SESSIONID"):
        pytest.skip("IG_SESSIONID not set")
    data = extract("https://www.instagram.com/reel/DTiy8MKEqux/")
    assert data["video_url"]


# cobalt routing tests are in test_cobalt.py and verified by integration scripts.


def test_unsupported_url_maps_to_use_cobalt():
    """TikTok /photo/ posts make yt-dlp raise 'Unsupported URL'. That must
    become the use_cobalt routing signal (so we fall back to Cobalt), not a
    generic extract_failed 502.

    Code-contract test: no network, just assert the mapping exists in both
    extract() and download_media().
    """
    import os as _os
    src = open(_os.path.join(_os.path.dirname(__file__), "..", "extractor.py")).read()
    assert '"unsupported url" in msg' in src
    assert '"unsupported url" in str(e).lower()' in src
    assert src.count('ExtractionError("use_cobalt")') >= 3
    # The classified error must be re-raised before the generic handler
    # flattens it into extract_failed.
    assert "except ExtractionError:" in src


def test_main_routes_use_cobalt_to_cobalt():
    """/api/extract and /api/download fall back to Cobalt for TikTok photo posts
    (use_cobalt) and for YouTube when yt-dlp/POT fails."""
    import os as _os
    src = open(_os.path.join(_os.path.dirname(__file__), "..", "main.py")).read()
    # TikTok photo fallback (extract + clip) still uses the use_cobalt guard.
    assert src.count('e.code != "use_cobalt"') >= 2
    # YouTube now falls back to Cobalt on any yt-dlp failure, not just use_cobalt.
    assert 'platform != "youtube"' in src
    assert 'platform == "youtube"' in src
    assert "_cobalt_media_file(" in src


def test_health_cobalt_reports_down_when_sidecar_unreachable(monkeypatch):
    """The sidecar can die while the backend stays up. /api/health still says
    "ok" in that state, so Instagram would break silently — hence a dedicated
    probe. Port 9 (discard) stands in for a dead sidecar.
    """
    from fastapi.testclient import TestClient

    import main as main_mod

    monkeypatch.setenv("COBALT_URL", "http://127.0.0.1:9")
    with TestClient(main_mod.app) as c:
        r = c.get("/api/health/cobalt")
    assert r.status_code == 503
    assert r.json()["status"] == "down"


def test_health_cobalt_requires_configuration(monkeypatch):
    from fastapi.testclient import TestClient

    import main as main_mod

    monkeypatch.setenv("COBALT_URL", "")
    with TestClient(main_mod.app) as c:
        r = c.get("/api/health/cobalt")
    assert r.status_code == 503
    assert "not configured" in r.json()["error"]
