"""Media extraction via yt-dlp. Returns clean (no-watermark) media metadata."""
import functools
import importlib.util
import os
import shutil
import sys
import tempfile

import yt_dlp
from yt_dlp.utils import DownloadError

from validation import is_photo_slideshow

# yt-dlp's YouTube signature/"n"-challenge solver shells out to `node`. If node
# is installed but not on PATH (common in some containers), extraction fails with
# "No video formats found" even with valid cookies. Prepend the usual node
# locations so yt-dlp can always find it.
for _node_dir in ("/usr/bin", "/usr/local/bin", "/opt/node/bin"):
    if os.path.isdir(_node_dir) and _node_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{os.environ.get('PATH', '')}:{_node_dir}"

# PO-token provider (bgutil-ytdlp-pot-provider) lets yt-dlp beat YouTube's bot
# wall WITHOUT account cookies: it requests a Proof-of-Origin token from a
# local provider backend that solves YouTube's BotGuard challenge. We use the
# Rust port (bgutil-ytdlp-pot-provider-rs) as that backend — a single static
# binary (bgutil-pot) running an HTTP server on POT_PROVIDER_URL. No Chrome,
# no Node, no account needed; safe from a datacenter IP.
# 1.3.x ships the plugin under yt_dlp_plugins, and yt-dlp auto-loads it
# through entry points when YoutubeDL is created. Do NOT import it here:
# importing registers the provider, and yt-dlp's plugin loader then imports
# the same module and trips its duplicate-provider assertion (the download
# would still work, but the log is noisy and some builds fail to load it).
# Check availability only.
_POT_PLUGIN = importlib.util.find_spec(
    "yt_dlp_plugins.extractor.getpot_bgutil_http"
) is not None

# The bgutil-pot Rust binary location (installed in the Docker image).
_POT_BINARY = os.getenv("POT_BINARY", "/usr/local/bin/bgutil-pot")
# Where the provider HTTP server listens (the Rust binary is launched with
# --address/--port to match this).
POT_PROVIDER_URL = os.getenv("POT_PROVIDER_URL", "http://127.0.0.1:4416").rstrip("/")

YOUTUBE_POT_ENABLED = os.getenv("YOUTUBE_POT_ENABLED", "1").strip().lower() not in (
    "0", "false", "no",
)


def _pot_binary_present() -> bool:
    return os.path.isfile(_POT_BINARY) and os.access(_POT_BINARY, os.X_OK)


# True only when the plugin is importable AND the Rust provider binary exists.
# This is what lets us defeat the bot wall from a datacenter IP without cookies.
YOUTUBE_USE_POT = _POT_PLUGIN and _pot_binary_present() and YOUTUBE_POT_ENABLED

# yt-dlp's Instagram extractor often needs an authenticated session (issue
# 17074): anonymous requests can get "empty media response" even for public
# reels. This is only the FALLBACK path now — Cobalt handles Instagram first
# and its anonymous cascade covers normally public posts. Operators may still
# set IG_SESSIONID (the sessionid cookie value from a logged-in browser) to
# help yt-dlp when Cobalt cannot fetch a rate-limited post.
IG_SESSIONID = os.getenv("IG_SESSIONID", "").strip()
# Browsers show the cookie URL-encoded (%3A for ':'); the jar needs it raw.
if "%" in IG_SESSIONID:
    from urllib.parse import unquote
    IG_SESSIONID = unquote(IG_SESSIONID)

_ig_cookie_file: str | None = None


def _ig_cookiefile() -> str | None:
    """Materialize a Netscape cookie jar for Instagram from IG_SESSIONID."""
    global _ig_cookie_file
    if not IG_SESSIONID:
        return None
    if _ig_cookie_file and os.path.isfile(_ig_cookie_file):
        return _ig_cookie_file
    fd, path = tempfile.mkstemp(prefix="tickless-ig-", suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write("# Netscape HTTP Cookie File\n")
        f.write(
            f".instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\t{IG_SESSIONID}\n"
        )
    _ig_cookie_file = path
    return path


# YouTube started challenging anonymous server-side requests from some
# cloud ranges. We can reuse browser cookies through either a raw cookie
# env var or yt-dlp's browser profile extraction.
YOUTUBE_COOKIE = os.getenv("YOUTUBE_COOKIE", "").strip()
YOUTUBE_COOKIE_BROWSER = os.getenv("YOUTUBE_COOKIE_BROWSER", "").strip()
YOUTUBE_SID = os.getenv("YOUTUBE_SID", "").strip()
YOUTUBE_SAPISID = os.getenv("YOUTUBE_SAPISID", "").strip()

_youtube_cookie_file: str | None = None


def _youtube_cookiefile() -> str | None:
    """Materialize a Netscape cookie jar for YouTube if cookie data exists.

    YOUTUBE_COOKIE accepts EITHER a single raw cookie value OR a full
    Netscape/PERL cookies.txt export (paste your whole cookies.txt). The full
    export is strongly preferred: YouTube's bot-wall requires the real auth
    cookies (CONSENT, __Secure-*, SID, SAPISID, etc.), which a single-value
    jar cannot satisfy.
    """
    global _youtube_cookie_file
    if _youtube_cookie_file and os.path.isfile(_youtube_cookie_file):
        return _youtube_cookie_file

    raw = (YOUTUBE_COOKIE or "").strip()
    if raw:
        # Full Netscape jar (contains newlines / "# Netscape" header)?
        if "\n" in raw or raw.startswith("#"):
            fd, path = tempfile.mkstemp(prefix="tickless-yt-", suffix=".txt")
            with os.fdopen(fd, "w") as f:
                f.write(raw if raw.endswith("\n") else raw + "\n")
            _youtube_cookie_file = path
            return path
        # Single raw cookie value (legacy): build a minimal jar.
        fd, path = tempfile.mkstemp(prefix="tickless-yt-", suffix=".txt")
        with os.fdopen(fd, "w") as f:
            f.write("# Netscape HTTP Cookie File\n")
            f.write(".youtube.com\tTRUE\t/\tTRUE\t0\tcookie\t" + raw + "\n")
        _youtube_cookie_file = path
        return path

    if YOUTUBE_SID or YOUTUBE_SAPISID:
        fd, path = tempfile.mkstemp(prefix="tickless-yt-", suffix=".txt")
        with os.fdopen(fd, "w") as f:
            f.write("# Netscape HTTP Cookie File\n")
            if YOUTUBE_SID:
                f.write(".youtube.com\tTRUE\t/\tTRUE\t0\tSID\t" + YOUTUBE_SID + "\n")
                f.write(".google.com\tTRUE\t/\tTRUE\t0\tSID\t" + YOUTUBE_SID + "\n")
            if YOUTUBE_SAPISID:
                f.write(".youtube.com\tTRUE\t/\tTRUE\t0\tSAPISID\t" + YOUTUBE_SAPISID + "\n")
                f.write(".google.com\tTRUE\t/\tTRUE\t0\tSAPISID\t" + YOUTUBE_SAPISID + "\n")
        _youtube_cookie_file = path
        return path

    if YOUTUBE_COOKIE_BROWSER:
        return "__browser__:" + YOUTUBE_COOKIE_BROWSER

    return None


def _platform_cookie_opts(url: str) -> dict:
    """Extra cookie/auth yt-dlp options for specific platforms."""
    if "instagram.com" in url or "instagr.am" in url:
        cookiefile = _ig_cookiefile()
        if cookiefile:
            return {"cookiefile": cookiefile}
    if "youtube.com" in url or "youtu.be" in url or "music.youtube.com" in url:
        cookiefile = _youtube_cookiefile()
        if cookiefile:
            return {"cookiefile": cookiefile}
    return {}


_YOUTUBE_PLAYER_CLIENTS = ("web", "android", "mweb", "tv.html5")
_YOUTUBE_LAST_PLAYER_CLIENT: str | None = None


def _yt_browser_fallback_opts(url: str) -> dict:
    """Try alternate YouTube player clients if cookies are not configured.

    Some ranges block default anonymous requests; mobile/web clients often
    still succeed without requiring real account cookies.
    """
    global _YOUTUBE_LAST_PLAYER_CLIENT
    out: dict = {}
    for client in _YOUTUBE_PLAYER_CLIENTS:
        if _try_yt_player_client(url, client):
            out["extractor_args"] = {"youtube": {"player_client": [client]}}
            _YOUTUBE_LAST_PLAYER_CLIENT = client
            return out
    return out


def _try_yt_player_client(url: str, client: str) -> bool:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extractor_args": {"youtube": {"player_client": [client]}},
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return bool(info)
    except Exception:
        return False


# yt-dlp's POT plugin loader rebinds sys.modules["extractor"] to the
# installed ytdlp_plugins.extractor package after an extraction (reproduced
# live: the next /api/health/config dies with ImportError: cannot import
# name 'YOUTUBE_COOKIE' from 'extractor'). The test suite hides this with
# conftest.py; the live server needs the same protection. Restore the local
# module before/after every yt-dlp operation and intercept imports.
_LOCAL_EXTRACTOR = sys.modules[__name__]


class _LocalExtractorFinder:
    def find_spec(self, name, path, target=None):  # noqa: A002
        if name != "extractor":
            return None
        return importlib.util.spec_from_file_location("extractor", __file__)


sys.meta_path.insert(0, _LocalExtractorFinder())


def _restore_local_extractor() -> None:
    if sys.modules.get("extractor") is not _LOCAL_EXTRACTOR:
        sys.modules["extractor"] = _LOCAL_EXTRACTOR


def _protect_extractor_module(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        _restore_local_extractor()
        try:
            return func(*args, **kwargs)
        finally:
            _restore_local_extractor()

    return wrapper


@_protect_extractor_module
def extract_raw(url: str) -> dict:
    """Full yt-dlp info dict (includes http_headers needed to fetch the CDN URL)."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        return dict(ydl.extract_info(url, download=False))


def _is_youtube_url(url: str) -> bool:
    u = url.lower()
    return any(h in u for h in ("youtube.com", "youtu.be", "m.youtube.com", "music.youtube.com"))


@_protect_extractor_module
def download_media(url: str, dest_dir: str, kind: str = "video") -> tuple[str, str, str]:
    """Download the clean media server-side via yt-dlp (it handles TikTok's
    CDN auth/headers correctly, unlike a plain HTTP client).

    Returns (file_path, title, uploader). Raises on failure.
    """
    is_audio = kind == "audio"
    # Reuse the extraction options so downloads get the same bot-wall
    # mitigation (PO-token extractor args, geo bypass) as metadata requests.
    # _YDL_OPTS sets skip_download=True; downloads must clear it.
    opts = {
        **{k: v for k, v in _YDL_OPTS.items() if k != "skip_download"},
        **_platform_cookie_opts(url),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": False,
        "outtmpl": f"{dest_dir}/%(id)s.%(ext)s",
        "restrictfilenames": True,
        "socket_timeout": 20,
        "retries": 5,
        "fragment_retries": 5,
    }
    if is_audio:
        opts["format"] = "bestaudio/best"
        if shutil.which("ffmpeg"):
            opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ]
        # Without ffmpeg (local dev only; the Docker image ships it) we
        # serve the original audio container instead of converting.

    # Video: prefer a clean H.264/AAC MP4 (plays everywhere, much smaller than
    # the AV1/Opus streams YouTube often serves first); if that selector is
    # unavailable, fall back to any MP4, then to separate streams merged by
    # ffmpeg.
    formats = ["bestaudio/best"] if is_audio else [
        "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]",
        "best[ext=mp4]/best",
        "bv*+ba/b",
    ]
    if not is_audio:
        opts["merge_output_format"] = "mp4"

    last_err = None
    for format_str in formats:
        attempt_opts = {**opts, "format": format_str}
        for _ in range(3):
            try:
                with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                last_err = None
                break
            except DownloadError as e:
                last_err = e
                # TikTok photo posts (/photo/ URLs) are not supported by
                # yt-dlp at all. Retrying cannot help, so bail out
                # immediately with the routing signal that tells the caller
                # to fall back to Cobalt, which serves them as photos.
                if "unsupported url" in str(e).lower():
                    raise ExtractionError("use_cobalt")
                # On YouTube bot-wall without effective cookies, try an
                # alternate player client without relying on account cookies.
                # When POT is enabled it should already have solved the
                # challenge, so don't replace its extractor args (that would
                # drop the PO-token provider).
                if (
                    "not a bot" in str(e).lower()
                    and _is_youtube_url(url)
                    and not _platform_cookie_opts(url)
                    and not YOUTUBE_USE_POT
                ):
                    attempt_opts = {**attempt_opts, **_yt_browser_fallback_opts(url)}
        if last_err is None:
            break
    if last_err is not None:
        raise last_err

    # Success: `info`/`ydl` come from the last successful attempt. Return
    # explicitly — this block used to be unreachable because it was indented
    # under the raise above.
    title = (info.get("title") or "").strip()
    uploader = (info.get("uploader") or info.get("creator") or "").strip()
    path = ydl.prepare_filename(info)
    if is_audio and shutil.which("ffmpeg"):
        path = path.rsplit(".", 1)[0] + ".mp3"
    return path, title, uploader


class ExtractionError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


_YDL_OPTS = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
    "noplaylist": False,
    # Best-effort: try to route around soft geo restrictions. This does NOT
    # defeat a hard uploader country-lock (that needs an egress IP in an
    # allowed country, i.e. a proxy/VPN), but it helps some regions.
    "geo_bypass": True,
    # yt-dlp 2026.12+ needs a JS runtime for YouTube. Node is already in the
    # image (Cobalt uses it); without a runtime yt-dlp falls back to
    # SABR-only clients and downloads 403.
    "js_runtimes": {"node": {}},
}
# When the PO-token provider is available (datacenter IP, no cookies), point
# the bgutil plugin at our local Rust provider HTTP server. Do not pin
# web_safari/web: current yt-dlp defaults (tv_samsung, visionos, web) return
# formats, and hardcoding an old client is what forces SABR/403.
if YOUTUBE_USE_POT:
    _YDL_OPTS["extractor_args"] = {
        "youtubepot-bgutilhttp": {"base_url": POT_PROVIDER_URL},
    }


_PROBE_SOCKET_TIMEOUT = 5


def _yt_probe_opts(client: str | None, use_pot: bool, force_ipv4: bool = False,
                  socket_timeout: int | None = None, retries: int | None = None) -> dict:
    """yt-dlp options for one health-probe variant.

    `use_pot=False` drops the bgutil extractor_args entirely, which lets the
    probe distinguish "POT token path is broken" from "YouTube is blocking
    this egress IP" (the live failure: both yt-dlp and Cobalt fail).
    """
    opts = {k: v for k, v in _YDL_OPTS.items() if k not in ("extractor_args", "skip_download")}
    opts.update({
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": _PROBE_SOCKET_TIMEOUT if socket_timeout is None else socket_timeout,
        "retries": 1 if retries is None else retries,
        "fragment_retries": 1,
    })
    if force_ipv4:
        # Some container images have a broken/missing IPv6 route; Node/yt-dlp
        # can then stall on AAAA records while IPv4 works. Opt-in per probe
        # variant so the health check can tell the two apart.
        opts["force_ipv4"] = True
    if use_pot:
        opts["extractor_args"] = {"youtubepot-bgutilhttp": {"base_url": POT_PROVIDER_URL}}
    if client:
        opts.setdefault("extractor_args", {})["youtube"] = {"player_client": [client]}
    return opts


@_protect_extractor_module
def probe_extract(url: str, client: str | None, use_pot: bool, force_ipv4: bool = False,
                  socket_timeout: int | None = None, retries: int | None = None) -> dict:
    """Non-raising extraction probe for /api/health/youtube?debug=1.

    Tries the default client set with POT, a few alternate player clients with
    POT, and the same without POT. Returns per-variant results so a live deploy
    can reveal whether POT is failing or the IP itself is blocked.
    """
    try:
        opts = _yt_probe_opts(client, use_pot, force_ipv4, socket_timeout, retries)
        opts.update(_platform_cookie_opts(url))
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            return {"ok": False, "error": "empty info"}
        return {"ok": True, "title": (info.get("title") or "")[:200],
                "has_video": bool(_pick_best_video(info))}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:600]}"}


def probe_extract_slow(url: str) -> dict:
    """Same as probe_extract but with a 20s socket timeout and 1 retry.

    Separates "YouTube is slow/unreachable from this egress" (the live debug
    showed 5s read timeouts) from "YouTube answers but blocks/limits us".
    """
    return probe_extract(url, None, True, False, socket_timeout=20, retries=1)


class _CollectingLogger:
    """Minimal yt-dlp logger that keeps the last few thousand chars of output."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def _add(self, msg) -> None:
        text = str(msg).replace("\n", " ")[:600]
        if len(self.lines) < 400:
            self.lines.append(text)

    def debug(self, msg) -> None:
        self._add(msg)

    def info(self, msg) -> None:
        self._add(msg)

    def warning(self, msg) -> None:
        self._add(msg)

    def error(self, msg) -> None:
        self._add(msg)


@_protect_extractor_module
def probe_extract_verbose(url: str) -> dict:
    """Run the default POT-enabled extraction with logging captured.

    The live failure is silent in the normal health response ("extract_failed"),
    which is why the debug variants all looked identical. This returns the
    yt-dlp log so a live deploy can show whether the bgutil POT plugin loaded,
    requested a token, and what YouTube actually answered.
    """
    logger = _CollectingLogger()
    opts = _yt_probe_opts(None, True, False, socket_timeout=20, retries=1)
    opts.update({"quiet": False, "no_warnings": False, "logger": logger})
    opts.update(_platform_cookie_opts(url))
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return {"ok": True, "title": (info.get("title") or "")[:200],
                "has_video": bool(_pick_best_video(info)), "logs": logger.lines[-120:]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:1500]}",
                "logs": logger.lines[-150:]}


def _pick_best_video(info: dict) -> dict | None:
    """Return the best video stream, preferring a combined video+audio format.

    YouTube from datacenter IPs often only exposes DASH streams (video-only
    and audio-only). Returning the video-only stream is fine: the downloader
    merges it with the audio track, and extract() still reports a usable
    video_url/audio_url pair.
    """
    formats = info.get("formats") or []
    combined = [
        f for f in formats
        if f.get("url")
        and f.get("vcodec") not in (None, "none")
        and f.get("acodec") not in (None, "none")
    ]
    if combined:
        combined.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0), reverse=True)
        return combined[0]
    video_only = [
        f for f in formats
        if f.get("url")
        and f.get("vcodec") not in (None, "none")
        and f.get("acodec") in (None, "none")
    ]
    if not video_only:
        return None
    video_only.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0), reverse=True)
    return video_only[0]


def _pick_best_audio(info: dict) -> dict | None:
    """Return the best audio-only stream (DASH audio, when present)."""
    formats = info.get("formats") or []
    candidates = [
        f for f in formats
        if f.get("url")
        and f.get("vcodec") in (None, "none")
        and f.get("acodec") not in (None, "none")
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda f: (f.get("abr") or 0, f.get("tbr") or 0), reverse=True)
    return candidates[0]


def _pick_h264_pair(info: dict) -> tuple[dict | None, dict | None]:
    """Pick the H.264/AAC pair download_media prefers, so extract() reports
    the resolution of the file the user will actually receive."""
    formats = info.get("formats") or []
    videos = [
        f for f in formats
        if f.get("url") and (f.get("vcodec") or "").startswith("avc1")
    ]
    if not videos:
        return None, None
    videos.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0), reverse=True)
    audios = [
        f for f in formats
        if f.get("url")
        and f.get("vcodec") in (None, "none")
        and f.get("acodec") not in (None, "none")
    ]
    m4a = [f for f in audios if f.get("ext") in ("m4a", "mp4")]
    pool = m4a or audios
    pool.sort(key=lambda f: (f.get("abr") or 0, f.get("tbr") or 0), reverse=True)
    return videos[0], (pool[0] if pool else None)


@_protect_extractor_module
def extract(url: str) -> dict:
    """Extract clean media info. Raises ExtractionError with a code on failure."""
    opts_base = {**_YDL_OPTS, **_platform_cookie_opts(url)}
    try:
        with yt_dlp.YoutubeDL(opts_base) as ydl:
            info = ydl.extract_info(url, download=False)
    except DownloadError as e:
        msg = str(e).lower()
        if ("empty media response" in msg or "login" in msg or "rate-limit" in msg or "rate limit" in msg or "not a bot" in msg):
            code = "ig_blocked" if "instagram" in msg else "extract_failed"
            is_yt_bot = _is_youtube_url(url) and "not a bot" in msg
            # If cookies are configured, retry WITH them first (this is what
            # actually beats the "confirm you're not a bot" wall from a
            # datacenter IP). Only fall back to anonymous player clients if
            # no cookies are present.
            if is_yt_bot:
                cookie_opts = _platform_cookie_opts(url)
                if cookie_opts:
                    try:
                        with yt_dlp.YoutubeDL({**_YDL_OPTS, **cookie_opts}) as ydl:
                            info = ydl.extract_info(url, download=False)
                        # Success with cookies -> continue below.
                    except Exception:
                        raise ExtractionError(code)
                elif YOUTUBE_USE_POT:
                    # Cookie-less bot-wall defeat: let the PO-token provider
                    # solve YouTube's Proof-of-Origin challenge. No account
                    # needed; use the current default client set.
                    try:
                        with yt_dlp.YoutubeDL(dict(_YDL_OPTS)) as ydl:
                            info = ydl.extract_info(url, download=False)
                    except Exception:
                        raise ExtractionError(code)
                else:
                    fallback = _yt_browser_fallback_opts(url)
                    if fallback:
                        try:
                            with yt_dlp.YoutubeDL({**opts_base, **fallback}) as ydl:
                                info = ydl.extract_info(url, download=False)
                        except Exception:
                            raise ExtractionError(code)
                    else:
                        raise ExtractionError(code)
            else:
                raise ExtractionError(code)
        # TikTok photo/slideshow posts use /photo/ URLs, which yt-dlp does not
        # support at all ("Unsupported URL"). Our own Cobalt instance handles
        # them fine and returns a photo picker, so surface a distinct code and
        # let the caller route to Cobalt instead of failing with a generic 502.
        if "unsupported url" in msg:
            raise ExtractionError("use_cobalt")
        # Geo / country lock: "not available in your country", "has not made
        # this video available", "country". Returns a clean message, not a 502.
        if "not available in your country" in msg or "not made this video available" in msg or "country" in msg or "geo" in msg:
            raise ExtractionError("unavailable")
        if "private" in msg or "unavailable" in msg or "not available" in msg:
            raise ExtractionError("unavailable")
        raise ExtractionError("extract_failed")
    except ExtractionError:
        # Already a classified error (use_cobalt, unavailable, ig_blocked...).
        # Must re-raise before the generic handler below flattens it into
        # extract_failed and loses the routing signal.
        raise
    except Exception:
        raise ExtractionError("extract_failed")

    if not info:
        raise ExtractionError("extract_failed")

    # Photo/slideshow post reached via a URL yt-dlp *did* parse. Cobalt can
    # serve these as a photo picker, so route there instead of telling the
    # user photos are unsupported.
    if is_photo_slideshow(info):
        raise ExtractionError("use_cobalt")

    best_video = _pick_best_video(info)
    best_audio = _pick_best_audio(info)
    # Report the H.264/AAC pair that download_media actually prefers, so the
    # resolution in the UI matches the delivered file (the max-res stream may
    # only exist as AV1).
    h264_video, h264_audio = _pick_h264_pair(info)
    if h264_video is not None:
        best_video = h264_video
        if h264_audio is not None:
            best_audio = h264_audio
    video_url = (best_video or {}).get("url") or info.get("url")
    if not video_url:
        raise ExtractionError("no_media")

    # Best audio-only stream (DASH audio when the video is video-only).
    audio_url = (best_audio or {}).get("url")

    return {
        "title": (info.get("title") or info.get("description") or "video")[:200],
        "author": info.get("uploader") or info.get("creator") or "",
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "video_url": video_url,
        "audio_url": audio_url,
        "width": (best_video or {}).get("width"),
        "height": (best_video or {}).get("height"),
    }
