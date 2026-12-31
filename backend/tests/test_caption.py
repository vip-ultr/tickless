"""Tests for the caption tool's pure logic and job validation.

These stay offline: no Groq key, no network, no real video. The end-to-end
paths are exercised manually with the Groq key (see the plan's acceptance
criteria); here we cover the decisions that must not regress.
"""
import asyncio

import pytest
from pydantic import ValidationError

import caption
from caption import (
    CaptionError,
    CaptionFramesRequest,
    CaptionJob,
    CaptionJobRequest,
    _clean_hashtags,
    _parse_json_content,
    create_caption_job,
    submit_caption_frames,
)


def _job(**overrides) -> CaptionJob:
    base = dict(
        id="test-job",
        upload_token="token",
        filename="clip.mp4",
        title="clip",
        duration_seconds=10.0,
        size_bytes=1000,
        length="medium",
        tone="casual",
        include_hashtags=False,
        hashtag_count=0,
        status="needs_frames",
        phase="awaiting_frames",
        transcript=".",
        word_count=1,
        speech_ratio=0.0,
        frames_manifest=[{"index": 0, "timestamp": 1.0, "data_url": "data:image/jpeg;base64,aa"}],
    )
    base.update(overrides)
    return CaptionJob(**base)


def _usable_job() -> CaptionJob:
    return _job(
        transcript="This is a long enough transcript to caption on its own with no visuals.",
        word_count=13,
        speech_ratio=0.9,
        frames_manifest=[],
    )


def test_clean_hashtags_dedupes_strips_hash_and_limits():
    raw = [
        "#fitness",
        "fitness",
        {"tag": "#  travel  tips"},
        "#fitness",
        "#",
        "",
        "#short",
    ]
    assert _clean_hashtags(raw, 3) == ["#fitness", "#traveltips", "#short"]


def test_clean_hashtags_disabled_returns_empty():
    assert _clean_hashtags(["#a", "#b"], 0) == []


def test_parse_json_content_handles_fences_and_prose():
    assert _parse_json_content('Sure!\n```json\n{"caption": "hi", "hashtags": ["#a"]}\n```\nDone') == {
        "caption": "hi",
        "hashtags": ["#a"],
    }
    with pytest.raises(ValueError):
        _parse_json_content("I could not produce JSON.")


def test_create_job_validates_length_tone_and_hashtag_count(monkeypatch):
    monkeypatch.setattr(caption.clipper, "source_path_for_token", lambda token: "/tmp/source.mp4")
    monkeypatch.setattr(
        caption,
        "_upload_info",
        lambda token: {
            "filename": "clip.mp4",
            "title": "clip",
            "duration_seconds": 12.0,
            "size_bytes": 1000,
        },
    )
    submitted = []
    monkeypatch.setattr(caption.caption_manager, "submit", lambda job: submitted.append(job))

    with pytest.raises(ValidationError):
        create_caption_job(
            CaptionJobRequest(upload_token="t", length="tiny", tone="casual")
        )

    # The route's Literal rejects bad lengths before this function sees them;
    # exercise the function guard directly by bypassing the model validation.
    bad_length = CaptionJobRequest(upload_token="t")
    object.__setattr__(bad_length, "length", "tiny")
    with pytest.raises(CaptionError) as exc:
        create_caption_job(bad_length)
    assert exc.value.status_code == 400

    with pytest.raises(CaptionError) as exc:
        create_caption_job(
            CaptionJobRequest(upload_token="t", length="short", tone="casual", include_hashtags=True, hashtag_count=7)
        )
    assert exc.value.status_code == 400

    job = create_caption_job(
        CaptionJobRequest(upload_token="t", length="short", tone="bold", include_hashtags=True, hashtag_count=8)
    )
    assert submitted == [job]
    assert job.length == "short"
    assert job.tone == "bold"
    assert job.include_hashtags is True
    assert job.hashtag_count == 8

    # Hashtags off clears the count rather than passing it through.
    off = create_caption_job(
        CaptionJobRequest(upload_token="t", length="long", tone="playful", include_hashtags=False, hashtag_count=15)
    )
    assert off.include_hashtags is False
    assert off.hashtag_count == 0

    custom = create_caption_job(
        CaptionJobRequest(upload_token="t", filename="my clip.mp4", length="short", tone="casual")
    )
    assert submitted[-1] is custom
    assert custom.filename == "my clip.mp4"
    assert custom.title == "my clip"


def test_submit_frames_rejects_too_thin_transcript():
    job = _job()
    caption.caption_manager._jobs[job.id] = job
    try:
        with pytest.raises(CaptionError) as exc:
            submit_caption_frames(job.id, [], transcript_only=True)
        assert exc.value.status_code == 400
        assert "too thin" in exc.value.detail
        assert job.status == "needs_frames"
    finally:
        caption.caption_manager._jobs.pop(job.id, None)


def test_submit_frames_rejects_invalid_index_and_over_limit():
    job = _job(
        frames_manifest=[
            {"index": 0, "timestamp": 1.0, "data_url": "data:image/jpeg;base64,aa"},
            {"index": 1, "timestamp": 2.0, "data_url": "data:image/jpeg;base64,bb"},
            {"index": 2, "timestamp": 3.0, "data_url": "data:image/jpeg;base64,cc"},
            {"index": 3, "timestamp": 4.0, "data_url": "data:image/jpeg;base64,dd"},
        ]
    )
    caption.caption_manager._jobs[job.id] = job
    try:
        with pytest.raises(CaptionError) as exc:
            submit_caption_frames(job.id, [0, 99], transcript_only=False)
        assert exc.value.status_code == 400

        with pytest.raises(CaptionError) as exc:
            submit_caption_frames(job.id, [0, 1, 2, 3], transcript_only=False)
        assert exc.value.status_code == 400
        assert "between 1 and 3" in exc.value.detail
    finally:
        caption.caption_manager._jobs.pop(job.id, None)


def test_submit_frames_transcript_only_when_usable_enqueues(monkeypatch):
    job = _usable_job()
    caption.caption_manager._jobs[job.id] = job
    enqueued = []
    monkeypatch.setattr(caption.caption_manager, "enqueue", lambda job_id: enqueued.append(job_id) or True)
    try:
        payload = submit_caption_frames(job.id, [], transcript_only=True)
        assert payload is not None
        assert payload["status"] == "processing"
        assert enqueued == [job.id]
        assert job.frames_used == []
        assert job.phase == "caption"
    finally:
        caption.caption_manager._jobs.pop(job.id, None)


def test_upload_rejects_unsupported_extension_and_empty_file():
    class FakeUpload:
        def __init__(self, filename, chunks=b""):
            self.filename = filename
            self._chunks = chunks

        async def read(self, _n):
            if self._chunks:
                chunk, self._chunks = self._chunks[:1], self._chunks[1:]
                return chunk
            return b""

    with pytest.raises(CaptionError) as exc:
        asyncio.run(caption.save_caption_upload(FakeUpload("song.mp3")))
    assert exc.value.status_code == 400
    assert "Unsupported file type" in exc.value.detail

    with pytest.raises(CaptionError) as exc:
        asyncio.run(caption.save_caption_upload(FakeUpload("clip.mp4")))
    assert exc.value.status_code == 400
    assert "empty" in exc.value.detail.lower()


def test_frames_request_model_defaults():
    req = CaptionFramesRequest()
    assert req.frame_indices == []
    assert req.transcript_only is False