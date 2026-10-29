"""Unit tests for cobalt_client routing shapes."""

from __future__ import annotations

import json
import os
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest


def _fresh_module():
    import importlib

    import cobalt_client
    importlib.reload(cobalt_client)
    return cobalt_client


class _Handler(BaseHTTPRequestHandler):
    def _send_json(self, code, payload):
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def do_GET(self):  # noqa: N802
        # Cold-start simulation: the server can be told to return 503 until
        # a flag flips (i.e. until it "wakes up").
        if getattr(self.server, "_tickless_cold", False):
            self._send_json(503, {"status": "error"})
            return
        self._send_json(200, {"status": "ok"})

    def do_POST(self):  # noqa: N802
        response = getattr(self.server, "_tickless_fake_response", {})
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())

    def log_message(self, *a): pass


class FakeCobaltServer:
    def __init__(self, response: dict, cold: bool = False):
        self.host = "127.0.0.1"
        self.server = socketserver.ThreadingTCPServer((self.host, 0), _Handler)
        self.server._tickless_fake_response = response
        self.server._tickless_cold = cold
        self.port = self.server.server_address[1]

    def start(self):
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()
        return t


def test_missing_url_raises_extract_failed():
    mod = _fresh_module()
    with pytest.raises(mod.ExtractionError) as exc:
        mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
    assert exc.value.code == "extract_failed"


def test_tunnel_response_shape():
    mod = _fresh_module()
    response = {
        "status": "tunnel",
        "url": "http://127.0.0.1:19001/dl",
        "filename": "some-video.mp4",
    }
    server = FakeCobaltServer(response)
    t = server.start()
    try:
        os.environ["COBALT_URL"] = f"http://{server.host}:{server.port}"
        mod = _fresh_module()
        d = mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
        assert d["video_url"] == response["url"]
        assert d["title"] == "some video"
    finally:
        t.join(timeout=2)


def test_error_response_maps_code():
    mod = _fresh_module()
    response = {
        "status": "error",
        "error": {"code": "cobalt.service-unsupported"},
    }
    server = FakeCobaltServer(response)
    t = server.start()
    try:
        os.environ["COBALT_URL"] = f"http://{server.host}:{server.port}"
        mod = _fresh_module()
        with pytest.raises(mod.ExtractionError) as exc:
            mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
        # cobalt.service-unsupported maps to Tickless unsupported.
        assert exc.value.code == "unsupported"
    finally:
        t.join(timeout=2)


def test_warmup_polls_until_cobalt_comes_up(monkeypatch):
    """Regression: a cold Cobalt must be polled until it responds, not fail
    on the first 503. Simulate Cobalt waking 0.9s after the first request."""
    mod = _fresh_module()
    monkeypatch.setenv("COBALT_WARMUP_BUDGET", "15")
    monkeypatch.setenv("COBALT_WARMUP_INTERVAL", "0.3")
    mod = _fresh_module()

    response = {"status": "tunnel", "url": "http://127.0.0.1:19002/dl", "filename": "w.mp4"}
    server = FakeCobaltServer(response, cold=True)
    t = server.start()
    # Flip from cold (503) to warm (200) after a short delay, mimicking a
    # Render free-tier wake-up.
    threading.Thread(
        target=lambda: (time.sleep(0.9), setattr(server.server, "_tickless_cold", False)),
        daemon=True,
    ).start()
    try:
        os.environ["COBALT_URL"] = f"http://{server.host}:{server.port}"
        mod = _fresh_module()
        # If warmup did NOT poll, the first 503 would surface as a failure.
        # It must succeed once the server wakes.
        d = mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
        assert d["video_url"] == response["url"]
    finally:
        t.join(timeout=3)


def test_warmup_eventually_gives_up_if_cobalt_never_comes_up(monkeypatch):
    """If Cobalt never wakes, the poll must time out (not hang forever) and
    report the transient 'waking' code.

    Note: a 503 from a *listening* server means the container IS up, so the
    warmup now treats any HTTP response as awake. To simulate a genuinely
    spun-down container we point at a closed port (connection refused),
    which is exactly what Render's internal routing returns for a stopped
    service.
    """
    monkeypatch.setenv("COBALT_WARMUP_BUDGET", "1")
    monkeypatch.setenv("COBALT_WARMUP_INTERVAL", "0.3")
    # Bind then close a port so nothing is listening -> connection refused.
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
    s.close()

    monkeypatch.setenv("COBALT_URL", f"http://127.0.0.1:{dead_port}")
    mod = _fresh_module()

    start = time.monotonic()
    with pytest.raises(mod.ExtractionError) as exc:
        mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
    elapsed = time.monotonic() - start
    # Must not hang indefinitely; should raise once the budget is spent.
    assert elapsed < 6
    # A never-waking Cobalt is transient, not a hard outage.
    assert exc.value.code == "extractor_waking"


def test_warmup_treats_any_http_response_as_awake(monkeypatch):
    """Regression: a listening server returning 503 means the container is
    UP (mid-boot), so we must proceed to the real POST rather than declaring
    it asleep. Previously a 503 was swallowed as 'still cold'."""
    monkeypatch.setenv("COBALT_WARMUP_BUDGET", "2")
    monkeypatch.setenv("COBALT_WARMUP_INTERVAL", "0.3")

    response = {"status": "tunnel", "url": "http://127.0.0.1:19003/dl", "filename": "x.mp4"}
    # Stays "cold" (GET returns 503) but IS listening the whole time.
    server = FakeCobaltServer(response, cold=True)
    t = server.start()
    try:
        monkeypatch.setenv("COBALT_URL", f"http://{server.host}:{server.port}")
        mod = _fresh_module()
        d = mod.cobalt_extract("https://www.instagram.com/reel/ABC/")
        assert d["video_url"] == response["url"]
    finally:
        t.join(timeout=3)


def test_tiktok_photo_post_titled_by_post_id(monkeypatch):
    """TikTok photo posts must be named from the post id, not a count phrase.

    Regression: without this the 34-photo post downloaded as "34 photos_1.jpg".
    """
    mod = _fresh_module()
    picker = [
        {"type": "photo", "url": f"https://example.com/p{i}.jpg"} for i in range(3)
    ]
    response = {"status": "picker", "picker": picker}
    server = FakeCobaltServer(response)
    t = server.start()
    try:
        monkeypatch.setenv("COBALT_URL", f"http://{server.host}:{server.port}")
        mod = _fresh_module()
        d = mod.cobalt_extract(
            "https://www.tiktok.com/@someone/photo/7668704036874489108"
        )
        assert d["title"] == "TikTok post 7668704036874489108"
        # Photo-only post: no video download button should be offered.
        assert d["video_url"] is None
        assert len(d["gallery"]) == 3
        assert set(d["gallery_types"]) == {"photo"}
    finally:
        t.join(timeout=3)


def test_tiktok_id_parses_photo_and_video_urls():
    mod = _fresh_module()
    assert (
        mod._tiktok_id("https://www.tiktok.com/@a.b/photo/7668704036874489108?_r=1")
        == "7668704036874489108"
    )
    assert (
        mod._tiktok_id("https://www.tiktok.com/@tiktok/video/7106594312292453675")
        == "7106594312292453675"
    )
    # Unresolved short links carry no id.
    assert mod._tiktok_id("https://vt.tiktok.com/ZS49Ro7Am/") is None


def test_loopback_thumbnails_are_stripped():
    """With cobalt as a loopback sidecar, its tunnel URLs are 127.0.0.1 —
    this container, not the user's browser. The thumbnail is the ONLY cobalt
    URL the browser loads directly (media is proxied server-side), so a
    loopback one must be dropped or it renders as a broken image.
    """
    mod = _fresh_module()
    assert mod._public_thumb("http://127.0.0.1:9000/tunnel?id=x") is None
    assert mod._public_thumb("http://localhost:9000/tunnel?id=x") is None
    assert mod._public_thumb(None) is None
    # Public CDN thumbnails must survive untouched.
    keep = "https://scontent.cdninstagram.com/v/t51/thumb.jpg"
    assert mod._public_thumb(keep) == keep


def test_ig_copyright_blocked_reel_is_not_served_as_a_photo(tmp_path):
    """A withheld Instagram video must never be delivered as its poster .jpg.

    Instagram answers the embed page for some GraphVideo reels WITHOUT a
    `video_url` field — the payload carries `context.copyright_blocked: true`
    and only exposes `display_url` (the poster frame). Two defects compounded:

      1. extractOldPost() fell through from the missing `video_url` straight
         to the `display_url` branch and labelled the post `isPhoto: true`,
         so the user got `instagram_<id>.jpg` — a still — for a video.
      2. getPost() judged each extraction stage by whether it returned JSON,
         not by whether it returned a file, so as soon as the embed page
         answered the cascade froze and the later graphql stage (which still
         carries the file) never ran.

    Drives the REAL instagram() service with a mocked global fetch, so the
    actual cascade runs rather than a re-implementation of it. Uses a real
    embed page captured from the affected post (fixture in backend/fixtures/).
    """
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("node not available")

    here = Path(__file__).parent
    helper = here.parent / "ig_cascade_test.mjs"
    fixture = here / "fixtures" / "instagram_embed_reel_copyright_blocked.html"
    if not fixture.exists():
        pytest.skip("instagram embed fixture not present")
    main_fixture = here / "fixtures" / "instagram_main_inline_reel.html"

    # The harness imports the vendored cobalt ESM tree, which needs its deps
    # installed. CI's backend job installs only Python requirements (the
    # Docker job is what exercises cobalt for real), so skip rather than fail.
    api_pkg = here.parent / "cobalt" / "api" / "package.json"
    api_modules = here.parent / "cobalt" / "api" / "node_modules"
    if not api_pkg.exists() or not api_modules.exists():
        pytest.skip("cobalt node_modules not installed (run pnpm install)")

    out = subprocess.run(
        ["node", str(helper), str(fixture)]
        + ([str(main_fixture)] if main_fixture.exists() else []),
        capture_output=True, text=True, timeout=120,
        # cobalt/api owns the package.json that scopes the vendored ESM tree;
        # backend/ has none, and node refuses to resolve it without one.
        cwd=here.parent / "cobalt" / "api",
    )
    assert out.returncode == 0, f"stdout:\n{out.stdout}\nstderr:\n{out.stderr}"
    assert "FAIL" not in out.stdout, out.stdout
    # Guard against the harness silently asserting nothing.
    assert out.stdout.count("PASS") >= 9, out.stdout
