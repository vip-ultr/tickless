"""Caption generation: upload -> transcript -> optional visual frames -> caption.

The flow is deliberately temp-only and stateless on disk: the uploaded source
lives under the existing clipped-upload root (swept after 1h), audio/frames are
temporary, and finished job results live in memory for a short TTL. There is no
Supabase table and no user history, matching the product's "we keep nothing"
promise (see /privacy).

Providers are Groq-hosted by default:
  ASR    whisper-large-v3-turbo
  Vision qwen/qwen3.8-27b (max 3 images per request)
  LLM    openai/gpt-oss-20b (fast/cheap; override with CAPTION_LLM_MODEL)
All keys/config come from the environment. The Groq key is server-side only.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import clipper
from pydantic import BaseModel
from typing import Literal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config (defaults are safe for the free Render tier; override in env)
# ---------------------------------------------------------------------------

CAPTION_MAX_UPLOAD_BYTES = int(float(os.getenv("CAPTION_MAX_UPLOAD_MB", "250")) * 1024 * 1024)
CAPTION_MAX_MINUTES = float(os.getenv("CAPTION_MAX_MINUTES", "30"))
CAPTION_JOB_TTL_SECONDS = int(float(os.getenv("CAPTION_JOB_TTL_SECONDS", "3600")))
CAPTION_MAX_CONCURRENT_JOBS = max(1, int(os.getenv("CAPTION_MAX_CONCURRENT_JOBS", "1")))
CAPTION_ASR_MODEL = os.getenv("CAPTION_ASR_MODEL", "whisper-large-v3-turbo")
CAPTION_LLM_MODEL = os.getenv("CAPTION_LLM_MODEL", "openai/gpt-oss-20b")
CAPTION_VISION_MODEL = os.getenv("CAPTION_VISION_MODEL", "qwen/qwen3.8-27b")
CAPTION_ASR_MAX_BYTES = int(float(os.getenv("CAPTION_ASR_MAX_MB", "25")) * 1024 * 1024)
CAPTION_TIMEOUT_SECONDS = float(os.getenv("CAPTION_TIMEOUT_SECONDS", "120"))
CAPTION_MAX_FRAMES = 3
CAPTION_FRAME_CANDIDATES = 6
CAPTION_LANGUAGE = "en"

ALLOWED_EXTENSIONS = {"mp4", "mov", "webm", "mkv"}
VALID_LENGTHS = {"short", "medium", "long"}
VALID_TONES = {"professional", "casual", "bold", "playful"}
VALID_HASHTAG_COUNTS = {3, 5, 8, 10, 15}

# Speech-thin heuristic: below any of these, ask the user for frames.
SPEECH_MIN_WORDS = 5
SPEECH_MIN_SECONDS = 3.0
SPEECH_MIN_RATIO = 0.08

LENGTH_GUIDANCE = {
    "short": "Short: about one punchy sentence, 20-30 words.",
    "medium": "Medium: about 2-3 sentences, 30-60 words.",
    "long": "Long: about 3-5 sentences, 60-110 words.",
}
TONE_GUIDANCE = {
    "professional": "Professional: clear, credible, no hype.",
    "casual": "Casual: conversational and friendly.",
    "bold": "Bold & hype: energetic and confident, but not misleading.",
    "playful": "Playful: light and witty, not silly.",
}


class CaptionError(Exception):
    def __init__(self, detail: str, status_code: int = 400, retryable: bool = False):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable


class CaptionUploadError(CaptionError):
    pass


class CaptionJobError(CaptionError):
    pass


class CaptionStateError(CaptionError):
    pass


class CaptionJobRequest(BaseModel):
    upload_token: str
    length: Literal["short", "medium", "long"] = "medium"
    tone: Literal["professional", "casual", "bold", "playful"] = "casual"
    include_hashtags: bool = False
    hashtag_count: int = 5
    # Original upload name, so the result/download keeps it instead of the
    # internal "source.<ext>" name used for the parked file.
    filename: str | None = None


class CaptionFramesRequest(BaseModel):
    frame_indices: list[int] = []
    transcript_only: bool = False


# ---------------------------------------------------------------------------
# Job model / manager
# ---------------------------------------------------------------------------


@dataclass
class CaptionJob:
    id: str
    upload_token: str
    filename: str
    title: str
    duration_seconds: float
    size_bytes: int
    length: str
    tone: str
    include_hashtags: bool
    hashtag_count: int

    status: str = "queued"          # queued|processing|needs_frames|done|error|canceled
    phase: str = "transcribe"       # transcribe|caption|awaiting_frames
    stage: str = "queued"
    progress: int = 0
    has_audio: bool = True
    transcript: str | None = None
    transcript_segments: list[dict] = field(default_factory=list)
    speech_ratio: float | None = None
    word_count: int | None = None
    frames_manifest: list[dict] = field(default_factory=list)
    frames_used: list[int] = field(default_factory=list)
    visual_brief: str | None = None
    caption: str | None = None
    hashtags: list[str] | None = None
    error: str | None = None
    retryable: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + CAPTION_JOB_TTL_SECONDS)


class CaptionJobManager:
    """In-memory job store with a small worker pool and a TTL sweeper.

    One worker by default on the free Render tier. Jobs are processed in a
    background thread so ffmpeg/Groq never block the event loop or an HTTP
    request. A backend restart loses jobs by design (no history).
    """

    def __init__(self) -> None:
        self._jobs: dict[str, CaptionJob] = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._workers: list[threading.Thread] = []
        self._sweeper: threading.Thread | None = None
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        for _ in range(CAPTION_MAX_CONCURRENT_JOBS):
            t = threading.Thread(target=self._worker_loop, name="caption-worker", daemon=True)
            t.start()
            self._workers.append(t)
        self._sweeper = threading.Thread(target=self._sweeper_loop, name="caption-sweeper", daemon=True)
        self._sweeper.start()
        logger.info("caption manager started (concurrency=%s, ttl=%ss)", CAPTION_MAX_CONCURRENT_JOBS, CAPTION_JOB_TTL_SECONDS)

    def submit(self, job: CaptionJob) -> None:
        if not self._started:
            self.start()
        with self._lock:
            self._jobs[job.id] = job
        self._queue.put(job.id)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return _job_payload(job) if job else None

    def enqueue(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
            self._queue.put(job_id)
            return True

    # -- internals ---------------------------------------------------------

    def _update(self, job: CaptionJob, **changes: Any) -> None:
        with self._lock:
            for key, value in changes.items():
                setattr(job, key, value)
            job.updated_at = time.time()

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            job_id = self._queue.get()
            if self._stop.is_set():
                self._queue.task_done()
                break
            job = self._jobs.get(job_id)
            if job is None:
                self._queue.task_done()
                continue
            try:
                if job.phase == "transcribe":
                    self._process_transcribe(job)
                elif job.phase == "caption":
                    self._process_caption(job)
                else:
                    self._fail(job, "This caption could not be processed.", retryable=False)
            except CaptionError as e:
                logging.exception("caption job %s failed: %s", job.id, e.detail)
                self._fail(job, e.detail, retryable=e.retryable)
            except Exception:
                logging.exception("caption job %s crashed", job.id)
                self._fail(job, "Something went wrong on our side. Try again in a moment.", retryable=True)
            finally:
                self._queue.task_done()

    def _sweeper_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._sweep()
            except Exception:
                logging.exception("caption sweeper failed")
            self._stop.wait(60)

    def _sweep(self) -> None:
        now = time.time()
        with self._lock:
            expired = [j for j in self._jobs.values() if j.expires_at < now]
            for job in expired:
                # Don't yank a job out from under a running worker.
                if job.status == "processing":
                    continue
                self._jobs.pop(job.id, None)
        for job in expired:
            if job.status != "processing":
                shutil.rmtree(clipper.upload_token_dir(job.upload_token), ignore_errors=True)

    # -- processing ---------------------------------------------------------

    def _process_transcribe(self, job: CaptionJob) -> None:
        self._update(job, status="processing", stage="extracting_audio", progress=10)
        source = clipper.source_path_for_token(job.upload_token)
        if not source or not os.path.isfile(source):
            raise CaptionJobError("This upload expired. Please upload the video again.", retryable=False)

        if not _has_audio(source):
            job.has_audio = False
            job.transcript = ""
            job.transcript_segments = []
            job.word_count = 0
            job.speech_ratio = 0.0
            self._prepare_frames(job)
            return

        audio_path = os.path.join(os.path.dirname(source), "audio.mp3")
        self._update(job, stage="extracting_audio", progress=15)
        _extract_audio(source, audio_path)

        self._update(job, stage="transcribing", progress=35)
        transcript, segments = _transcribe(audio_path)
        job.transcript = transcript
        job.transcript_segments = segments
        job.word_count = sum(len(s.get("text", "").split()) for s in segments if s.get("text", "").strip())
        speech_seconds = sum(
            max(0.0, float(s.get("end", 0)) - float(s.get("start", 0)))
            for s in segments
            if s.get("text", "").strip()
        )
        job.speech_ratio = round(speech_seconds / job.duration_seconds, 4) if job.duration_seconds > 0 else 0.0

        self._update(job, stage="analyzing", progress=55)
        if (
            job.word_count < SPEECH_MIN_WORDS
            or speech_seconds < SPEECH_MIN_SECONDS
            or job.speech_ratio < SPEECH_MIN_RATIO
        ):
            self._prepare_frames(job)
            return

        job.phase = "caption"
        self._process_caption(job)

    def _process_caption(self, job: CaptionJob) -> None:
        if job.frames_used:
            self._update(job, stage="vision", progress=70)
            try:
                job.visual_brief = _describe_frames(job)
            except CaptionError:
                # If we have a usable transcript, continue without visuals.
                if not job.transcript:
                    raise
                logging.warning("vision failed for job %s; continuing with transcript", job.id)
            self._update(job, stage="writing", progress=85)
        elif job.transcript:
            self._update(job, stage="writing", progress=85)
        else:
            raise CaptionJobError(
                "We couldn't find enough speech or frames to write a caption. "
                "Try a different video or add frames.",
                retryable=False,
            )

        _generate_caption(job)
        self._update(job, status="done", stage="done", progress=100, error=None, retryable=False)
        job.expires_at = time.time() + CAPTION_JOB_TTL_SECONDS
        # The result is in memory; the source/audio/frames are no longer needed.
        shutil.rmtree(clipper.upload_token_dir(job.upload_token), ignore_errors=True)
        logger.info("caption job %s done (%d words)", job.id, job.word_count or 0)

    def _prepare_frames(self, job: CaptionJob) -> None:
        manifest = _build_frame_manifest(job)
        job.frames_manifest = manifest
        job.frames_used = []
        job.visual_brief = None
        job.phase = "awaiting_frames"
        job.status = "needs_frames"
        job.stage = "frames"
        job.progress = 60
        job.error = None
        job.retryable = False

    def _fail(self, job: CaptionJob, detail: str, retryable: bool) -> None:
        self._update(
            job,
            status="error",
            stage="error",
            progress=100,
            error=detail,
            retryable=retryable,
        )
        job.expires_at = time.time() + CAPTION_JOB_TTL_SECONDS


# A module-level singleton; started from the FastAPI startup event.
caption_manager = CaptionJobManager()


# ---------------------------------------------------------------------------
# Public API helpers used by main.py
# ---------------------------------------------------------------------------

async def save_caption_upload(file: Any) -> dict[str, Any]:
    """Validate/store an uploaded video and return its token + metadata.

    Streams to disk (250MB uploads must not occupy 250MB of RAM).
    """
    filename = (getattr(file, "filename", None) or "upload.mp4").strip()
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise CaptionUploadError(
            "Unsupported file type. Try MP4, MOV, WebM, or MKV.",
            status_code=400,
        )

    token = secrets.token_urlsafe(16)
    workdir = clipper.park_upload(token, filename)
    source = os.path.join(workdir, f"source.{ext}")
    size = 0
    try:
        with open(source, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > CAPTION_MAX_UPLOAD_BYTES:
                    raise CaptionUploadError(
                        "That file is too large (max 250 MB).",
                        status_code=413,
                    )
                out.write(chunk)
        if size == 0:
            raise CaptionUploadError("That file is empty.", status_code=400)

        duration = clipper.ffprobe_duration(source)
        if duration is None:
            raise CaptionUploadError(
                "We couldn't read that video. Try another file.",
                status_code=400,
            )
        if duration > CAPTION_MAX_MINUTES * 60:
            raise CaptionUploadError(
                f"This video is too long (max {int(CAPTION_MAX_MINUTES)} minutes).",
                status_code=400,
            )
        return {
            "upload_token": token,
            "filename": filename,
            "title": filename.rsplit(".", 1)[0] or "video",
            "duration_seconds": round(duration, 2),
            "size_bytes": size,
        }
    except CaptionError:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise CaptionUploadError("We couldn't process that video. Try another file.", status_code=400)


def create_caption_job(req: Any) -> CaptionJob:
    if req.length not in VALID_LENGTHS:
        raise CaptionError("Choose a valid caption length.", status_code=400)
    if req.tone not in VALID_TONES:
        raise CaptionError("Choose a valid tone.", status_code=400)
    count = int(req.hashtag_count or 0)
    if req.include_hashtags and count not in VALID_HASHTAG_COUNTS:
        raise CaptionError("Choose 3, 5, 8, 10, or 15 hashtags.", status_code=400)
    if not req.include_hashtags:
        count = 0
    if not clipper.source_path_for_token(req.upload_token):
        raise CaptionStateError("This upload expired. Please upload the video again.", status_code=404)

    job = CaptionJob(
        id=secrets.token_urlsafe(24),
        upload_token=req.upload_token,
        filename="video",
        title="video",
        duration_seconds=0,
        size_bytes=0,
        length=req.length,
        tone=req.tone,
        include_hashtags=bool(req.include_hashtags),
        hashtag_count=count,
    )
    # Fill metadata from the parked source (the upload endpoint already
    # validated it; re-reading keeps this helper independent of the upload
    # response shape).
    info = _upload_info(req.upload_token)
    job.duration_seconds = float(info.get("duration_seconds") or 0)
    job.size_bytes = int(info.get("size_bytes") or 0)
    original_name = (req.filename or info.get("filename") or "video").strip()
    job.filename = original_name
    job.title = original_name.rsplit(".", 1)[0] or "video"
    if job.duration_seconds <= 0:
        raise CaptionJobError("We couldn't read that video's length. Try another file.", status_code=400)
    caption_manager.submit(job)
    return job


def _upload_info(upload_token: str) -> dict[str, Any]:
    source = clipper.source_path_for_token(upload_token)
    if not source:
        return {}
    return {
        "filename": os.path.basename(source),
        "duration_seconds": clipper.ffprobe_duration(source) or 0,
        "size_bytes": os.path.getsize(source) if os.path.isfile(source) else 0,
        "title": os.path.basename(source).rsplit(".", 1)[0] or "video",
    }


def get_caption_job(job_id: str) -> dict[str, Any] | None:
    return caption_manager.get(job_id)


def _transcript_usable(job: CaptionJob) -> bool:
    """True when the transcript is long/rich enough to caption on its own."""
    return bool(
        job.transcript
        and job.transcript.strip()
        and (job.word_count or 0) >= SPEECH_MIN_WORDS
        and (job.speech_ratio or 0.0) >= SPEECH_MIN_RATIO
    )


def submit_caption_frames(job_id: str, frame_indices: list[int], transcript_only: bool) -> dict[str, Any] | None:
    with caption_manager._lock:
        job = caption_manager._jobs.get(job_id)
    if job is None:
        raise CaptionStateError("Caption job not found.", status_code=404)
    if job.status != "needs_frames":
        raise CaptionStateError("This job is waiting for frames or is already complete.", status_code=409)
    if transcript_only:
        if not _transcript_usable(job):
            raise CaptionError(
                "This video's transcript is too thin to caption on its own. "
                "Select at least one frame.",
                status_code=400,
            )
        indices: list[int] = []
    else:
        if not frame_indices:
            raise CaptionError("Select at least one frame.", status_code=400)
        indices = list(dict.fromkeys(int(i) for i in frame_indices))
        if len(indices) < 1 or len(indices) > CAPTION_MAX_FRAMES:
            raise CaptionError(f"Select between 1 and {CAPTION_MAX_FRAMES} frames.", status_code=400)
        valid = {int(f.get("index", -1)) for f in job.frames_manifest}
        if any(i not in valid for i in indices):
            raise CaptionError("One or more selected frames are invalid.", status_code=400)

    job.frames_used = indices
    job.phase = "caption"
    job.status = "processing"
    job.stage = "vision" if indices else "writing"
    job.progress = 65 if indices else 80
    job.error = None
    job.retryable = False
    caption_manager.enqueue(job_id)
    return _job_payload(job)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _job_payload(job: CaptionJob) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "filename": job.filename,
        "title": job.title,
        "duration_seconds": round(job.duration_seconds, 2) if job.duration_seconds else None,
        "has_audio": job.has_audio,
        "transcript": job.transcript,
        "speech_ratio": job.speech_ratio,
        "word_count": job.word_count,
        "frames": job.frames_manifest if job.status == "needs_frames" else [],
        "frames_used": job.frames_used if job.status == "done" else [],
        "caption": job.caption,
        "hashtags": job.hashtags if job.status == "done" else None,
        "error": job.error,
        "retryable": job.retryable,
    }


# ---------------------------------------------------------------------------
# FFmpeg helpers
# ---------------------------------------------------------------------------


def _ffmpeg_binary() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise CaptionJobError("Video processing is unavailable on the server.", status_code=500)
    return path


def _has_audio(path: str) -> bool:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=index", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=30,
        )
        return bool(out.stdout.strip())
    except Exception:
        return False


def _extract_audio(source: str, out_path: str) -> None:
    cmd = [
        _ffmpeg_binary(), "-y", "-v", "error",
        "-i", source, "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", "16000",
        "-c:a", "libmp3lame", "-b:a", "64k",
        out_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0 or not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise CaptionJobError(
            "We couldn't extract the audio from that video. Try another file.",
            status_code=400,
        )
    # Groq's free ASR request limit is 25MB. 30 minutes at 64kbps is ~14MB,
    # but re-encode to 32k if a weird file/bitrate pushes it over.
    if os.path.getsize(out_path) > CAPTION_ASR_MAX_BYTES:
        smaller = out_path + ".32k.mp3"
        proc = subprocess.run(
            [_ffmpeg_binary(), "-y", "-v", "error", "-i", out_path,
             "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "32k", smaller],
            capture_output=True, text=True, timeout=300,
        )
        if proc.returncode == 0 and os.path.getsize(smaller) < os.path.getsize(out_path):
            os.replace(smaller, out_path)
        else:
            shutil.rmtree(smaller, ignore_errors=True)
            raise CaptionJobError(
                "That audio is too large for transcription. Try a shorter video.",
                status_code=400,
            )


def _ffmpeg_frame(src: str, timestamp: float, out_path: str, scale: int, quality: int) -> bool:
    t = max(0.0, float(timestamp))
    cmd = [
        _ffmpeg_binary(), "-y", "-v", "error",
        "-ss", f"{t:.3f}", "-i", src,
        "-frames:v", "1", "-vf", f"scale={scale}:-2",
        "-q:v", str(quality), out_path,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.SubprocessError:
        return False
    return proc.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 0


def _data_url(path: str, mime: str = "image/jpeg") -> str:
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")


def _build_frame_manifest(job: CaptionJob) -> list[dict]:
    source = clipper.source_path_for_token(job.upload_token)
    if not source or not os.path.isfile(source):
        raise CaptionJobError("This upload expired. Please upload the video again.", status_code=404)
    if job.duration_seconds <= 0:
        raise CaptionJobError("We couldn't read that video's length. Try another file.", status_code=400)

    frame_dir = os.path.join(os.path.dirname(source), "frames")
    os.makedirs(frame_dir, exist_ok=True)
    manifest: list[dict] = []
    duration = float(job.duration_seconds)
    for i in range(CAPTION_FRAME_CANDIDATES):
        # Center each candidate in its sixth of the video.
        timestamp = duration * (i + 0.5) / CAPTION_FRAME_CANDIDATES
        out = os.path.join(frame_dir, f"thumb-{i}.jpg")
        if not _ffmpeg_frame(source, timestamp, out, 480, 4):
            continue
        try:
            manifest.append({
                "index": len(manifest),
                "timestamp": round(timestamp, 2),
                "data_url": _data_url(out),
            })
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass
    if not manifest:
        raise CaptionJobError(
            "We couldn't prepare preview frames from that video. Try another file.",
            status_code=400,
        )
    return manifest


def _full_frame_data_urls(job: CaptionJob) -> list[str]:
    source = clipper.source_path_for_token(job.upload_token)
    if not source:
        raise CaptionJobError("This upload expired. Please upload the video again.", status_code=404)
    by_index = {int(f["index"]): float(f["timestamp"]) for f in job.frames_manifest}
    frame_dir = os.path.join(os.path.dirname(source), "full")
    os.makedirs(frame_dir, exist_ok=True)
    urls: list[str] = []
    for n, idx in enumerate(job.frames_used):
        ts = by_index.get(int(idx))
        if ts is None:
            continue
        out = os.path.join(frame_dir, f"full-{n}.jpg")
        if not _ffmpeg_frame(source, ts, out, 1280, 8):
            continue
        try:
            urls.append(_data_url(out))
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass
    if not urls:
        raise CaptionJobError("We couldn't read those frames. Try selecting different ones.", status_code=400)
    return urls


# ---------------------------------------------------------------------------
# Groq clients / model calls
# ---------------------------------------------------------------------------

_groq_client_instance = None
_groq_lock = threading.Lock()


def _groq_client():
    global _groq_client_instance
    if _groq_client_instance is not None:
        return _groq_client_instance
    with _groq_lock:
        if _groq_client_instance is None:
            key = os.getenv("GROQ_API_KEY", "").strip()
            if not key:
                raise CaptionJobError(
                    "Caption generation isn't configured. Please try again later.",
                    status_code=503,
                    retryable=False,
                )
            try:
                from groq import Groq
            except Exception as exc:  # dependency missing in the image
                logging.exception("groq SDK unavailable")
                raise CaptionJobError(
                    "Caption generation isn't configured. Please try again later.",
                    status_code=503,
                    retryable=False,
                ) from exc
            _groq_client_instance = Groq(api_key=key, timeout=CAPTION_TIMEOUT_SECONDS)
        return _groq_client_instance


def _retry_status(exc: Exception) -> int | None:
    return (
        getattr(exc, "status_code", None)
        or getattr(getattr(exc, "response", None), "status_code", None)
    )


def _call_with_retry(fn, attempts: int = 2):
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last = exc
            status = _retry_status(exc)
            if i >= attempts - 1:
                raise
            # Retry rate limits/server errors and network-level failures; do
            # not retry auth/model/validation errors.
            if status is not None and 400 <= status < 500 and status != 429:
                raise
            time.sleep(1.2 * (i + 1))
    raise last  # pragma: no cover


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from a Groq SDK object or its dict form.

    The SDK's parsed models differ between versions: some expose segments as
    objects, newer ones return dicts. Reading both keeps the transcript and
    word counts correct regardless of which shape the API sends.
    """
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _transcribe(audio_path: str) -> tuple[str, list[dict]]:
    client = _groq_client()
    with open(audio_path, "rb") as audio:
        result = _call_with_retry(lambda: client.audio.transcriptions.create(
            file=audio,
            model=CAPTION_ASR_MODEL,
            language=CAPTION_LANGUAGE,
            response_format="verbose_json",
            timestamp_granularities=["segment", "word"],
            temperature=0,
        ))

    segments: list[dict] = []
    for seg in getattr(result, "segments", None) or []:
        segments.append({
            "start": float(_field(seg, "start", 0) or 0),
            "end": float(_field(seg, "end", 0) or 0),
            "text": str(_field(seg, "text", "") or ""),
            "no_speech_prob": float(_field(seg, "no_speech_prob", 0) or 0),
            "avg_logprob": float(_field(seg, "avg_logprob", 0) or 0),
        })
    text = str(getattr(result, "text", None) or "".join(s["text"] for s in segments)).strip()
    return text, segments


def _parse_json_content(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("model did not return JSON")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError("model returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("model JSON was not an object")
    return data


def _chat_json(prompt: str, *, system: str | None = None, repair: bool = False) -> dict:
    client = _groq_client()
    content = prompt
    if repair:
        content = ("The previous answer was not valid JSON or did not follow the schema. "
                   "Return only the JSON object, nothing else.\n\n" + prompt)
    messages = [
        {"role": "system", "content": system or "You are a helpful media-processing assistant. Return valid JSON when asked."},
        {"role": "user", "content": content},
    ]

    def _call() -> str:
        try:
            completion = client.chat.completions.create(
                model=CAPTION_LLM_MODEL,
                messages=messages,
                temperature=0.3,
                max_completion_tokens=900,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            # Some models/routes reject json_object; retry once without it.
            status = _retry_status(exc)
            if status is not None and 400 <= status < 500 and status != 429:
                completion = client.chat.completions.create(
                    model=CAPTION_LLM_MODEL,
                    messages=messages,
                    temperature=0.3,
                    max_completion_tokens=900,
                )
            else:
                raise
        return completion.choices[0].message.content or ""

    return _parse_json_content(_call_with_retry(_call))


def _describe_frames(job: CaptionJob) -> str:
    image_urls = _full_frame_data_urls(job)
    client = _groq_client()
    content = [{"type": "text", "text": (
        "These frames come from one video, listed in chronological order. "
        "Describe what is happening in each frame, read all visible text, "
        "and note the objects, scenes, and actions. Do not invent anything "
        "that is not visible. Return JSON: "
        "{\"frames\":[{\"index\":0,\"description\":\"...\"}], "
        "\"visual_summary\":\"...\"}"
    )}]
    for url in image_urls:
        content.append({"type": "image_url", "image_url": {"url": url}})

    def _call() -> str:
        try:
            completion = client.chat.completions.create(
                model=CAPTION_VISION_MODEL,
                messages=[{"role": "user", "content": content}],
                temperature=0.2,
                max_completion_tokens=1200,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            status = _retry_status(exc)
            if status is not None and 400 <= status < 500 and status != 429:
                completion = client.chat.completions.create(
                    model=CAPTION_VISION_MODEL,
                    messages=[{"role": "user", "content": content}],
                    temperature=0.2,
                    max_completion_tokens=1200,
                )
            else:
                raise
        return completion.choices[0].message.content or ""

    raw = _call_with_retry(_call)
    try:
        data = _parse_json_content(raw)
        parts = []
        for frame in data.get("frames") or []:
            if isinstance(frame, dict) and frame.get("description"):
                parts.append(str(frame["description"]).strip())
        summary = str(data.get("visual_summary") or "").strip()
        if parts or summary:
            bits = []
            if parts:
                bits.append("Frames: " + " | ".join(parts))
            if summary:
                bits.append(f"Summary: {summary}")
            return "\n".join(bits)
    except Exception:
        pass
    # Fallback: the model still returned usable text.
    return "Visual notes:\n" + raw.strip()


def _clean_hashtags(raw: Any, count: int) -> list[str]:
    if count <= 0:
        return []
    tags: list[str] = []
    for item in raw or []:
        if isinstance(item, dict):
            item = item.get("tag") or item.get("hashtag") or item.get("name")
        if not item:
            continue
        tag = re.sub(r"\s+", "", str(item)).lstrip("#")
        tag = re.sub(r"[^\w#]", "", tag, flags=re.UNICODE)
        if not tag or tag == "#":
            continue
        if tag not in tags:
            tags.append(tag)
        if len(tags) >= count:
            break
    return ["#" + t if not t.startswith("#") else t for t in tags[:count]]


def _generate_caption(job: CaptionJob) -> None:
    has_transcript = bool(job.transcript and job.transcript.strip())
    has_visual = bool(job.visual_brief and job.visual_brief.strip())
    if not has_transcript and not has_visual:
        raise CaptionJobError(
            "We couldn't find enough speech or frames to write a caption. "
            "Try a different video or add frames.",
            status_code=400,
        )
    parts = ["Write an English social-media caption for this video."]
    if has_transcript:
        parts.append("Transcript:\n" + job.transcript.strip())
    if has_visual:
        parts.append("Visual notes:\n" + job.visual_brief.strip())
    parts.append(LENGTH_GUIDANCE.get(job.length, LENGTH_GUIDANCE["medium"]))
    parts.append(f"Tone: {TONE_GUIDANCE.get(job.tone, TONE_GUIDANCE['casual'])}")
    if job.include_hashtags:
        parts.append(
            f"Include exactly {job.hashtag_count} relevant hashtags at the end of the "
            "hashtags array. Use no spaces inside hashtags, and make them specific "
            "to the content rather than generic."
        )
    else:
        parts.append("Do not include hashtags. Return an empty hashtags array.")
    parts.append(
        'Return only this JSON object: {"caption": string, "hashtags": [string]}. '
        "Do not include the hashtags inside the caption."
    )

    system = (
        "You write accurate, engaging social media captions. Use only the supplied "
        "transcript and visual notes; never invent facts, quotes, events, or claims. "
        "Write in English. If the content is too unclear, produce a generic but "
        "accurate caption rather than fabricated details."
    )

    data: dict | None = None
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            data = _chat_json("\n\n".join(parts), system=system, repair=attempt > 0)
            break
        except Exception as exc:
            last_error = exc
    if data is None:
        raise CaptionJobError(
            "Something went wrong while writing the caption. Try again in a moment.",
            status_code=502,
            retryable=True,
        ) from last_error

    caption = str(data.get("caption") or "").strip()
    if not caption:
        raise CaptionJobError(
            "The caption model returned an empty caption. Please try again.",
            status_code=502,
            retryable=True,
        )

    hashtags = _clean_hashtags(data.get("hashtags") or [], job.hashtag_count if job.include_hashtags else 0)
    if job.include_hashtags and len(hashtags) != job.hashtag_count:
        # One more targeted attempt, then accept what we have rather than
        # inventing irrelevant tags.
        try:
            repair_prompt = (
                "\n\nYou returned %d hashtags but requested %d. Return exactly "
                "%d relevant hashtags in the hashtags array."
                % (len(hashtags), job.hashtag_count, job.hashtag_count)
            )
            data2 = _chat_json("\n\n".join(parts) + repair_prompt, system=system, repair=True)
            repaired = _clean_hashtags(data2.get("hashtags") or [], job.hashtag_count)
            if repaired:
                hashtags = repaired
        except Exception:
            pass

    job.caption = caption
    job.hashtags = hashtags
    logger.info("caption job %s: caption %d chars, %d hashtags", job.id, len(caption), len(hashtags))


# ---------------------------------------------------------------------------
# Export for the app/startup
# ---------------------------------------------------------------------------

__all__ = [
    "CaptionJob",
    "CaptionJobManager",
    "caption_manager",
    "save_caption_upload",
    "create_caption_job",
    "get_caption_job",
    "submit_caption_frames",
    "CaptionError",
    "CaptionUploadError",
    "CaptionJobError",
    "CaptionStateError",
]