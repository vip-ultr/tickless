# Caption Feature Plan — Tickless

> **Status:** **BUILT — locally verified 2026-12-31; not deployed.**
> **Companion page:** `/caption` (shipped).
> **Scope:** real ASR + LLM captions, English only, upload-only, async jobs, temp-only, no accounts/history.
> **Record:** This was the pre-build handoff. It is now a historical record; what actually shipped, the verification runs, and the deliberate deviations are in §0, and [CHANGELOG.md](../CHANGELOG.md) carries the post-date entries.

This plan was written after reading the `my-video-clipper` repo and the Tickless `/clip` implementation. One important finding: **the clipper repo does not contain a working video-reading model.** Its `whisper.ts` is a mock, its AI clip scoring is mock, and Whisper is not a dependency. The real model-adjacent path is Deepgram for subtitles (when a key is set) plus FFmpeg. This plan therefore reuses the clipper's FFmpeg/upload/processing UX patterns and ports the real pipeline into Tickless's Python backend, with real Groq models. If the founder has a different branch/repo with real model code, it can replace the provider adapters, but the architecture below should still hold.

## 0. Implementation record (2026-12-31)

**Built.**
- Backend: `backend/caption.py` (job manager, upload validation, ASR, speech heuristic, 6-frame manifest, vision, caption/hashtag generation, cleanup) plus `/api/caption/upload`, `/api/caption/jobs`, `GET /api/caption/jobs/{id}`, and `POST /api/caption/jobs/{id}/frames` in `backend/main.py`; `/api/health/caption` and config flags. `groq` was added to `requirements.txt`; the key is server-side only.
- Frontend: `src/app/caption/page.tsx`, `src/components/CaptionEditor.tsx`, nav/footer/sitemap entries, and the privacy/terms/FAQ copy. The UI uploads automatically on file selection, then takes one click to generate; it shows length/tone/hashtag options, a 1–3 frame picker, a transcript-only fallback when the transcript is usable, progress, copy, and `.txt` download.
- Tests: `backend/tests/test_caption.py` (9 tests: option validation, hashtag/JSON parsing, frame limits, transcript-only guard, upload rejections, original-name handling). `tests/test_clip.py` gained a libx264 capability check so the two H.264 re-encode tests skip on this dev box's ffmpeg build (the Docker image has libx264); the mpeg4 input fallback keeps the helper usable.

**Verified live (real Groq key, real FFmpeg).**
- Clear-speech clip (12.05 s): correct transcript, 29 words, speech ratio ~0.996, caption + exactly 5 hashtags, no frames needed.
- Music-only clip (12 s): correctly reached `needs_frames` with a 6-frame manifest; selecting frames [0, 3] produced a vision-based caption and 3 hashtags.
- A thin transcript is refused for transcript-only by the backend (unit-tested).

**Verification runs.**
- `pytest tests/test_caption.py`: 9 passed.
- Full non-live backend suite: 101 passed, 9 skipped, 2 deselected (skips are the live/network tests and the dev ffmpeg's missing libx264; the deploy image runs them).
- Frontend `tsc --noEmit` and ESLint on all changed files: clean. `npm run build`: compiled successfully; `/caption` is generated as a static route.
- Browser check on `/caption`: uploaded `speech.mp4`, generated a caption, and used Copy/Download; then reset, uploaded `music.mp4`, hit the frame picker, selected 2 frames, submitted, and received a visual caption (title "music"). No console errors.

**Deliberate deviations from the plan.**
- Headline is "Speech in. Caption out." rather than "Turn any video into a caption that fits."; the rest of the copy follows §4.2/§13.
- The file uploads automatically when selected (one fewer click); the plan described an explicit upload progress bar, which is not implemented — the UI shows an "Uploading…" state and the job reports percentage progress.
- 1–3 frames are accepted, not exactly 3 (3 remains the vision/API maximum).
- "Use transcript only" is rejected server-side when the transcript is too thin; the plan's manual path needed that guard.
- The original upload filename is passed through and shown in the result; without it the parked file would appear as `source.<ext>`.
- faster-whisper was researched but **not added**: Groq hosted ASR works and the Render free-tier spike was not run. It remains an optional zero-marginal-cost/privacy fallback, not part of this build (see §12).
- Link mode, other languages, 6+ frames, and a new platform remain post-build.

## 1. Summary

Add a `/caption` tool where a user uploads a video, chooses caption length, tone, and whether/how many hashtags to include, and receives an editable English caption they can copy or download as a `.txt`.

The backend:

- parks the uploaded video in temp only,
- extracts audio and transcribes it with a real ASR model,
- checks how much speech there is,
- if speech is thin, asks the user to select a few frames and has a vision model describe them,
- sends the transcript and/or visual notes to an LLM to write the caption and hashtags,
- returns the result for the current session, then cleans up; nothing is written to Supabase or a user history.

Upload-only for now. Link/paste mode can reuse the existing `/api/extract` / `/api/clip` download flow later. Async jobs, temp-only, no accounts, no caption history. Caps: 250 MB upload and 30 minutes duration (both enforced). The backend stays on Render for now; the code should be portable to the future host.

## 2. Decisions (locked from the founder)

1. **Real ASR + real LLM**, not mocks. Free-first: Groq is the primary provider; verify its free-tier coverage and billing before relying on it. Fallbacks exist if a free tier does not cover the chosen model.
2. **Visual understanding when speech is thin.** After transcription, if speech is insufficient, the user selects a few frames; a vision model reads them. Groq's current vision model supports up to 3 images per request, so v1 uses 3 frames (a few). More frames can be handled with multiple requests later.
3. **English only for now.** ASR can be pinned to English; the caption prompt is English. Non-English audio may transcribe poorly until language selection is added.
4. **User controls:** caption length (Short/Medium/Long), tone (a few options), hashtags on/off, and hashtag count when hashtags are on.
5. **Upload only for now.** Later, paste links through the existing fetch/clip flow.
6. **Async jobs**, temp-only, no history, no accounts. Job/result live in server memory with a TTL; the user copies/downloads before cleanup. A backend restart loses in-flight/finished jobs by design.
7. **Caps:** 250 MB upload and 30 minutes duration. Both are enforced (size does not always imply duration).
8. **Backend stays on Render** until the founder chooses a new platform. Do not block work on that decision. The feature should not require the YouTube download path (upload-only), so the current YouTube egress issue is unrelated.
9. **Plan first, then build.** Write this plan (and the docs index) before implementation. Test locally before pushing to Git. Update privacy/terms if needed.
10. **Page name:** `/caption`. Design should look like the other Tickless pages (dark, glass, lime/cyan), borrowing the clipper's upload/processing flow patterns.

## 3. Users and flows

- **Guest user, short speech video:** uploads, picks options, generates, gets a caption, copies/downloads.
- **Guest user, little/no speech:** uploads, picks options, starts generation, system detects thin speech, asks for 3 frames, user selects, generation resumes, caption uses visual context.
- **Error cases:** file too large/long, unsupported format, no speech and no frames, provider failure/rate limit, processing timeout. Clear message + retry/new video.
- **No account/history:** nothing to sign in, no saved captions; the result lives only for the current job/session (in-memory TTL).

## 4. Page design, UX, and copy

### 4.1 Route and layout

- `frontend/src/app/caption/page.tsx` — metadata (title/description/canonical), `Navbar`, `ConsentBanner`, `AdSlot` (leaderboard, then in-content), `main className="mx-auto max-w-3xl px-5"`, `CaptionTool`, `Footer`.
- Add `Caption` to:
  - `frontend/src/lib/config.ts` → `NAV_LINKS` (footer/product),
  - `frontend/src/components/Navbar.tsx` → `SHEET_LINKS` (desktop/mobile menu),
  - `frontend/src/app/sitemap.ts` → `/caption` (priority ~0.8).
- Optional later: a home-page link/feature card. Not required for v1.
- Use the existing Tickless design system: Geist, midnight base, glass cards, `--brand-primary` lime, cyan accent, `tx-muted`, `btn-brand`, `rounded-2xl`, `max-w-3xl`, `p-5`/responsive spacing, lucide icons, `framer-motion` only if needed. Do not copy the clipper's black/white Next 14 UI; borrow its upload/processing UX flow.

### 4.2 Page copy (v1)

**Header**

- Eyebrow: `Caption any video`
- H1: `Turn any video into a caption that fits.`
- Body: `Upload a video, choose a length and tone, and tell us whether you want hashtags. We'll read the audio — and a few frames when there isn't enough speech — and give you a caption you can edit and copy. English only for now. Nothing is stored.`

**How it works (small 3-step block, optional but recommended)**

1. `Upload your video` — `MP4, MOV, WebM or MKV, up to 250 MB and 30 minutes.`
2. `Choose your style` — `Length, tone, and how many hashtags you want (if any).`
3. `Copy your caption` — `Edit it, copy it, or download it as a text file. Nothing is saved.`

**Upload zone**

- Label: `Select a video (max 250 MB, 30 minutes)`
- Dropzone: `Drag & drop your video` / `or click to browse`
- After selection: file name, size, and duration (when known), with a `Remove`/`Change` action.
- Help: `Accepted: MP4, MOV, WebM, MKV. The video is processed temporarily and deleted after the job.`
- Upload progress: `Uploading… 42%` (or a progress bar).

**Options**

- Section label: `Caption style`
- Length: `Length` — options `Short`, `Medium`, `Long`.
  - Helper: `Short: one punchy line. Medium: a few sentences. Long: a fuller story.`
- Tone: `Tone` — options `Professional`, `Casual`, `Bold & hype`, `Playful`.
  - Helper: `Choose the voice that fits the video.`
- Hashtags: `Include hashtags` toggle (default off).
  - When on: `How many hashtags?` — options `3`, `5`, `8`, `10`, `15`.
  - Helper: `Relevant hashtags are added to the caption. You can still copy the caption alone.`
- Primary button: `Generate caption`
- Secondary/helper: `Upload only for now. Link support comes later.`

**Processing**

- Progress title: `Writing your caption`
- Steps:
  - `Extracting audio`
  - `Transcribing`
  - `Checking the speech` (or `Looking at your frames` if frame mode)
  - `Writing the caption`
  - `Finishing`
- Use an aria-live status and disable the generate button while running. Do not fake exact progress; use stage-based progress.

**Frame picker (when speech is thin)**

- Title: `This video has little speech`
- Body: `Add a few frames so the caption can reflect what's happening. Select 3 frames.`
- Filmstrip of candidate frames with timestamps; click to select/deselect; selected state clear.
- Actions: `Auto-pick` (choose 3 useful frames), `Use these frames`, maybe `Use transcript only` if there is enough transcript to continue, and `Back`/change video.
- Helper: `Frames are temporary and are deleted with the job. You can continue without frames if the transcript is enough.`
- If the user selects 0 and the transcript is insufficient: show `Add 3 frames, or try a video with more speech.` (or a retry).
- If the user selects more than 3: cap at 3 for v1 (Groq vision limit); show `Select up to 3 frames.`

**Result**

- Title: `Your caption`
- Video preview (optional): native `<video controls>` with the local object URL; useful to confirm the source.
- Editable textarea labeled `Caption` (the user can edit before copying).
- If hashtags were generated: a `Hashtags` section with chips/list and a `Copy hashtags` button. Show the count chosen.
- Actions:
  - `Copy caption` — copies the edited caption only.
  - `Copy caption + hashtags` — copies caption + newline + hashtags (if hashtags exist).
  - `Download .txt` — downloads the same combination (caption only or caption + hashtags, depending on a small toggle/label). Simpler: `Download caption (.txt)` copies the same as `Copy caption`; include hashtags in a second file? Keep one `.txt` with the current display: caption + hashtags if enabled. Plan: `Download .txt` includes the caption and, if hashtags were generated, a hashtags line. The copy buttons give precise control.
  - `New video` — resets the tool.
- Transcript: a collapsible `Transcript` details element with the text (and maybe timestamps in v1 just text). Label `What we heard` / `Transcript`.
- If frames were used: a small note `Used 3 frames for context.`
- Privacy note: `Your video and caption are not saved. They are processed temporarily and deleted.`
- Error/empty states as listed in §4.5.

**Footer note on the page (small):** `Upload-only, English-only for now. Captions are generated by AI; review them before publishing.`

### 4.3 States, errors, and edge cases

- **Empty:** upload prompt.
- **Uploading:** progress; cancel/remove maybe.
- **Invalid file:** unsupported type, >250 MB, >30 min, corrupt/unreadable, no audio stream (for a video with no audio: still allow frame-only? If no audio, the ASR yields no speech → frame picker; if no frames/no visual, error). The plan: allow video without audio; it will go frame-only. If the video has no audio and the user doesn't add frames, show a clear error.
- **Processing failure:** provider error/timeout/rate limit; `Something went wrong while generating this caption. Try again.` + `Try again` / `New video`. Do not show raw provider errors to users; log server-side.
- **Needs frames:** show picker; if the user aborts, allow returning to options/upload.
- **No speech/no frames:** `We couldn't find enough speech or frames to write a caption. Try a different video or add frames.`
- **Job lost/backend restart:** `This caption session expired. Please generate it again.` (No history by design.)
- **Rate limit:** `Too many requests. Please wait a moment and try again.`
- **Mobile:** options stack, frame picker horizontally scrollable/grid, result textarea full width, buttons full-width/stacked where needed.
- **Accessibility:** labels, keyboard-operable frame selection (radio buttons or buttons with aria-pressed), focus rings, aria-live for status/errors, sufficient contrast, 16px inputs (global CSS), reduced motion respected, no drag-only upload (click/browse fallback).
- **Performance:** client-side size check before upload; server duration check; show a note that long videos take longer; do not block the UI on the request (async polling).

### 4.4 Deliberately out of scope for v1

- Link/paste mode (later via the existing `/api/extract` + `/api/clip` flow).
- Languages other than English.
- Caption history/accounts/cloud save.
- Burning captions/subtitles into the video (the tool returns text).
- Platform-specific hashtag sets (YouTube/TikTok/IG) — generic hashtags for v1; add a platform selector later if wanted.
- Custom brand/emoji/URL/CTA fields, multiple captions per video, regeneration variants (could add later).
- More than 3 frames in v1 (Groq vision limit); 6+ via multiple requests later.

## 5. Backend design

### 5.1 Shape

- New module `backend/caption.py` (or `backend/services/caption.py`) containing:
  - job store/manager (in-memory, TTL),
  - upload parking/reuse of `clipper.park_upload`, `source_path_for_token`, `ffprobe_duration`, `sweep_expired_uploads`,
  - FFmpeg audio/frame extraction helpers,
  - ASR, vision, and LLM client adapters,
  - speech analysis and frame-selection logic,
  - caption/hashtag generation/validation,
  - cleanup.
- New routes in `backend/main.py` (same API key/rate-limit style as `/api/clip/upload` and `/api/extract`):
  - `POST /api/caption/upload` (multipart `file`)
  - `POST /api/caption/jobs` (JSON options + upload token)
  - `GET /api/caption/jobs/{job_id}`
  - `POST /api/caption/jobs/{job_id}/frames` (selected frame indices)
  - `POST /api/caption/jobs/{job_id}/cancel` (optional; nice for abandoned jobs)
- Add `groq` to `backend/requirements.txt` (pure Python; no system binaries; ffmpeg/ffprobe already in the image). No Dockerfile/start.sh change for the Groq-only path. If a local faster-whisper fallback is added later, that will need a model download/memory strategy and possibly a Dockerfile change.
- Add `GROQ_API_KEY` and optional caption config to `backend/.env.example` and the Render env. Keep the key server-side; never `NEXT_PUBLIC_GROQ...`.
- Optional: expose `caption_groq_configured`/models in `/api/health/config` (no secret) and a `/api/health/caption` that checks config, not a paid inference call. The existing daily health workflow can stay TikTok-focused; a caption config flag is enough for now.

### 5.2 Data model (in-memory)

```python
@dataclass
class CaptionJob:
    id: str                      # unguessable token/ULID
    upload_token: str
    original_filename: str
    title: str
    duration_seconds: float
    size_bytes: int
    language: str = "en"
    length: str                  # short|medium|long
    tone: str                    # professional|casual|bold|playful
    include_hashtags: bool
    hashtag_count: int
    status: str                  # queued|processing|needs_frames|done|error|canceled
    stage: str                   # uploading|extracting_audio|transcribing|analyzing|frames|writing|finishing
    progress: int                # 0-100, stage-based/approximate
    transcript: str | None
    transcript_segments: list | None
    speech_ratio: float | None
    word_count: int | None
    frames_manifest: list[dict] | None   # [{index, timestamp, data_url}]
    frames_used: list[int] | None
    visual_brief: str | None
    caption: str | None
    hashtags: list[str] | None
    error: str | None            # user-safe code/message
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
```

- Storage: a module-level dict guarded by a lock, plus a TTL/sweep (e.g., 1 hour for job results; uploads/audio/frames removed as soon as they are no longer needed; source cleanup on a 1-hour sweep or after processing). No Supabase, no disk persistence beyond temp.
- The existing `clipper.sweep_expired_uploads` sweeps `/tmp/tickless-clips` after 1 hour. To keep it simple, caption uploads can use the same root/helpers (tokens are opaque; `/api/clip` requiring the key is not a leak), or add a `CAPTION_TMP_DIR` and a small generic sweep. Recommended: reuse the helpers with a separate caption root/TTL if easy; otherwise share the 1-hour sweep. The plan should not leave temp files behind.
- Job IDs and upload tokens are unguessable (`secrets.token_urlsafe`). Frame data URLs are short-lived in the job response; no public permanent URLs.
- Concurrency: the free Render tier needs a cap. `CAPTION_MAX_CONCURRENT_JOBS` default 1 (or 2 if memory/disk allow); extra jobs wait in a queue with a `queued` status. This protects the 512 MB-style free instance and avoids simultaneous large ffmpeg/Groq calls. Rate limit uploads/jobs per IP (slowapi) as with other routes (e.g., 10/minute upload, 5/minute job creation; tune).

### 5.3 API contract (v1)

All job endpoints use the same API key as `/api/clip` (`X-Tickless-Key`, or `key` query for plain navigation where applicable). If `TICKLESS_API_KEY` is unset (local dev), allow; otherwise require it.

**`POST /api/caption/upload`**

- Multipart `file`. Validate API key, content type starts with `video/`, size ≤ 250 MB, non-empty; write to temp under a token; `ffprobe` duration ≤ 30 min; return:
  ```json
  {"upload_token": "...", "filename": "clip.mp4", "title": "clip.mp4",
   "duration_seconds": 12.4, "size_bytes": 1234567}
  ```
- Errors: `401` unauthorized, `400` invalid type/no file, `413` too large, `422`/`400` too long/unreadable/no audio? (no audio is allowed → frame path; maybe don't reject at upload), `429` rate limit.

**`POST /api/caption/jobs`**

- Body: `{"upload_token": "...", "length": "medium", "tone": "casual", "include_hashtags": true, "hashtag_count": 5}`
- Validate options (length/tone enums, hashtag count 3/5/8/10/15 when hashtags on; if off, ignore count), upload token exists and not expired.
- Create job (`queued`), start a background worker (subject to concurrency), return `202`:
  ```json
  {"job_id": "...", "status": "queued", "stage": "queued"}
  ```
- If the upload is missing/expired: `404`/`400`.

**`GET /api/caption/jobs/{job_id}`**

- Returns the job state, e.g.:
  ```json
  {"job_id": "...", "status": "needs_frames", "stage": "analyzing",
   "progress": 45, "duration_seconds": 12.4,
   "transcript": null, "speech_ratio": 0.02, "word_count": 2,
   "frames": [{"index": 0, "timestamp": 1.2, "data_url": "data:image/jpeg;base64,..."}, ...],
   "caption": null, "hashtags": null, "error": null}
  ```
- When `done`: include `transcript`, `speech_ratio`, `caption`, `hashtags`, `frames_used`, maybe `visual_brief` (optional; avoid exposing too much), and `expires_at`.
- When `error`: include a user-safe `error` code/message and `retryable` bool.
- Polling from the frontend every ~2 s; the server should be cheap and not run inference on GET.

**`POST /api/caption/jobs/{job_id}/frames`**

- Body: `{"frame_indices": [0, 2, 4]}` (3 max; indices from the manifest).
- Validates job is `needs_frames`, indices valid/unique/≤3, then resumes: extract full frames, vision analysis, combine, generate caption, `done`.
- Returns the updated job (or `202` with status `processing`); frontend polls GET.
- If the job is not `needs_frames`, return `409`.

**`POST /api/caption/jobs/{job_id}/cancel`** (optional)

- Cancels a queued/processing job if feasible; marks `canceled`; cleans temp. Frontend "Cancel" maybe not necessary for v1; include if simple.

**Error shape:** `{"detail": "User-safe message"}` or a JSON body with `error`/`code` as appropriate; keep consistent with the app. The frontend maps codes to messages.

### 5.4 Job lifecycle / frame flow

1. Upload → token/duration.
2. Create job with options → `queued`.
3. Worker: `extracting_audio` → `transcribing` → `analyzing`.
4. If speech is sufficient: `writing` (caption + hashtags) → `done`; clean audio/frames; keep result in memory until TTL.
5. If speech is thin: `needs_frames` with a manifest of candidate frames (thumbnails/data URLs + timestamps). Frontend shows the picker. User selects 3 (or 1-3/auto) → `POST /frames` → `processing` (`frames`/`writing`) → `done`.
6. If the user chooses transcript-only and the transcript is enough, allow completion without frames; if not, ask for frames or show an error.
7. Cancel/expiry/cleanup: remove audio/frames/source per policy; mark `canceled`/`expired`; the frontend can show an expired state.

**Speech heuristic (configurable):**

- Use Whisper `verbose_json` segments: sum durations of segments with meaningful text/low `no_speech_prob`, count words, average `avg_logprob`.
- Treat as "thin" if, e.g., speech seconds < 3 or words < 5 or speech ratio < ~0.08, or the transcript is empty; tune with real samples. Also allow the user to add frames manually if desired (optional "Add frames" link even when speech is sufficient; v1 auto-prompt only, or add a small link).
- If the audio has no speech and no frames are added, return a clear error rather than inventing a caption.

**Frame manifest:**

- Extract ~6 candidate frames evenly spaced (or near scene changes) via ffmpeg; create small JPEG thumbnails (data URLs, e.g., 320-480px wide) with timestamps; return up to 6-9. The user selects 3.
- On selection, extract/re-encode 3 full frames (e.g., 1280px wide, JPEG q80) and base64 them for Groq. (Or use the thumbnails if resolution is sufficient; full frames are safer for text.)
- Groq vision: `qwen/qwen3.8-27b`, chat completions with 3 image content parts, JSON mode, prompt to describe each frame, read on-screen text, identify objects/scenes/actions, and produce a `visual_summary` + per-frame descriptions. If 6 frames are allowed later, two requests (3+3); v1 3.
- If the video has some speech, include the transcript in the caption context in addition to the visual brief; if no speech, the visual brief carries the content.

### 5.5 ASR / LLM / vision providers (free-first)

**Primary: Groq** (free API key; server-side).

- ASR: `whisper-large-v3-turbo` (fast, cheap; docs: $0.04/hour, 25 MB free-tier request / 100 MB dev, max 100 MB, 10 s minimum billed) or `whisper-large-v3` ($0.111/hour, more accurate). Use `response_format=verbose_json`, `timestamp_granularities=["segment","word"]`, `language="en"`, temperature 0. Extract mono 16 kHz/64 kbps audio so a 30-minute video is ~14 MB, under the 25 MB free-request limit; if a file exceeds it, chunk or re-encode/fall back (30 min at 64 kbps should fit; enforce/verify).
- Caption LLM: a Groq chat model. Candidates from the catalog: `openai/gpt-oss-20b` (fast/cheap; $0.17/$0.36 per 1M tokens if billed) or `openai/gpt-oss-120b` (higher quality; $0.33/$0.71 per 1M), or a model confirmed available on the free tier. Use JSON/structured output for `{caption, hashtags}`. Choose after the free-tier verification; keep it configurable (`CAPTION_LLM_MODEL`).
- Vision: `qwen/qwen3.8-27b` (multimodal; 3 images per request; 20 MB image URL limit; JSON mode supported). Use 3 frames per request. `meta-models/muse-spark-open` supports 5 but is limited preview/contact; not needed for v1.

**Free-tier verification gate (important):**

- Groq's catalog lists per-token/hour prices and rate limits for the developer plan, and the ASR docs mention a 25 MB free-tier request limit. The plan must not assume every model/operation is free. Before building/pushing, with the founder's key, run small live calls: ASR a <25 MB audio, vision 3 images, one LLM completion; check whether the free tier covers them and what the actual rate/quotas/billing are. Record the results in this plan.
- If Groq's free tier does not cover the chosen models/usage, fallbacks (config-only via a provider interface):
  - ASR: local `faster-whisper` (free marginal cost, but a poor fit for the current Render free plan — see the reality check below) or a free hosted ASR tier (e.g., Deepgram/AssemblyAI free allowances, if keys are available).
  - LLM: another free/cheap provider (e.g., Google Gemini free tier, Cloudflare Workers AI free, or a local model if the host can run it) via the same interface.
  - Vision: a free multimodal option (Gemini free tier, Cloudflare Workers AI, local VLM) or, if none, limit the tool to audio-only with a clear notice; the founder wants visual, so this fallback should be solved before launch, not silently dropped.
- No paid service is to be enabled without the founder's approval. Set a Groq spend limit/alarm if available; monitor usage. The user has no money; the plan must default to free tiers and fail loudly if a paid path would be needed.

**Render free-tier reality check (important for faster-whisper):**

The current Render free web service is **0.1 CPU / 512 MB RAM**, with an **ephemeral filesystem** (no persistent disk on free), spins down after 15 minutes without inbound traffic (~1 minute cold start), and may suspend free services that initiate uncommonly high outbound traffic. Measured app footprint today is ~213–231 MB peak under 3 concurrent downloads, against the 512 MB cap.

faster-whisper model weights (FP16 `model.bin`): **tiny ~75 MB, base ~145 MB, small ~483 MB** (medium/large are far larger). `compute_type="int8"` reduces in-memory/compute cost, but the downloaded/cache weights remain those sizes, and the cache is lost on redeploy/restart/spin-down because there is no free persistent disk. Runtime Hugging Face downloads therefore mean: slow first use, repeated downloads after every cold start, possible service-initiated-traffic/threshold issues, and disk use. Baking the model into the Docker image avoids runtime downloads but grows the image/build time (base ~145 MB, small ~483 MB) and may hit build/image practical limits.

At 0.1 CPU, CPU Whisper transcription is the bigger constraint: a 30-minute audio with base/small could take a very long time (and the plan's 30-minute cap is probably too high for local ASR on this plan). A spike is required before relying on it:

1. Add faster-whisper behind an env flag (e.g., `CAPTION_ASR_PROVIDER=faster-whisper`), model `tiny` or `base`, `compute_type="int8"`, lazy singleton load, and an optional pre-baked model path. Add `libgomp1`/OpenMP if CTranslate2 needs it; `faster-whisper` supports Python 3.12.
2. Deploy/test on the **free** Render instance (not just the dev machine). Measure peak RSS (target comfortable headroom under 512 MB with the app idle and during a job), CPU/time for 30 s / 5 min / 30 min audio, cold start with a baked vs downloaded model, OOM/restart behavior, and Hugging Face download/traffic behavior.
3. Check transcript quality vs Groq Whisper on sample clips (clear speech, accented/background noise, music/noise).
4. Decision: use faster-whisper only if tiny/base int8 passes for the intended duration/quality with safe memory headroom. Otherwise use Groq Whisper (if free) or another hosted free ASR; if local ASR is kept, lower the duration cap (e.g., ~10 minutes) and keep concurrency 1. Do not add the dependency/image weight to production until the spike passes.

**Provider interface:**

- `Transcriber.transcribe(audio_path) -> Transcript(text, segments, word_count, speech_ratio, ...)` with a Groq implementation and a local/fallback implementation.
- `Vision.describe_frames(image_paths/data_urls) -> VisualBrief` with a Groq Qwen implementation and a fallback implementation.
- `CaptionGenerator.generate(context, options) -> {caption, hashtags}` with a Groq chat implementation and a fallback.
- This keeps model swaps config-only and tests mockable.

### 5.6 Caption/hashtag generation logic

- Build a context block: transcript (with timestamps if useful), optional visual summary/frame descriptions, duration, maybe a note "English caption".
- Length mapping (define precisely in code/plan):
  - Short: ~1 sentence, target ≤ 25-30 words.
  - Medium: ~2-3 sentences, ~25-60 words.
  - Long: ~3-5 sentences, ~60-110 words.
- Tone descriptors:
  - Professional: clear, credible, no hype.
  - Casual: conversational, friendly.
  - Bold & hype: energetic, confident, not misleading.
  - Playful: light, witty, not silly.
- Hashtags: if enabled, ask for exactly `hashtag_count` relevant hashtags (no spaces, no punctuation inside, `#` prefixed), relevant to the content, not generic-only; dedupe/validate; if the model returns too many/few/invalid, retry once and/or normalize. If disabled, request an empty list and do not append any. Hashtags go on a separate line after the caption (or the API returns them separately; the frontend decides display/copy).
- Prompt guardrails: English only; do not invent facts/quotes/events not in the transcript/visuals; if the content is unclear, produce a generic but accurate caption or return an error/ask for frames; no platform-specific claims; avoid misleading hashtags; cap length.
- Structured JSON output; parse and validate; if malformed, one retry with a repair prompt; if still invalid, fall back to extracting caption/hashtags from text or return a safe error. The frontend can display an error rather than malformed output.
- Temperature: low (e.g., 0.2-0.5) for consistency; maybe 0.3. Do not use a temperature that invents content.

### 5.7 Limits, security, privacy, cleanup

- Upload: ≤250 MB, ≤30 min, video containers/codes accepted by ffmpeg (mp4/mov/webm/mkv; validate with ffprobe, not just MIME), non-empty, API key, rate limits. Store under a temp root with a random token; path traversal guards (existing helpers).
- Processing: ffmpeg/ffprobe as subprocess arg lists (no shell), timeouts (audio extraction, frame extraction, ASR/LLM), max concurrent jobs (default 1), memory/disk awareness. Do not load the whole video into memory; ffmpeg reads from the parked file. Groq ASR uploads the extracted audio (≤25 MB). 
- Privacy: no Supabase/history; temp files deleted after processing/TTL; job/result in memory with TTL. The video/audio/transcript/visual notes/text are sent to Groq (and any fallback provider) for inference; the provider may have its own retention/terms. This must be disclosed in the privacy page and the tool's small note. "We keep nothing" should be phrased as "Tickless does not store it; it is processed by our inference provider and temp files are deleted" — not an absolute claim that no data leaves the server. Check Groq's data/training terms and state only what is accurate (no training promises unless confirmed).
- Security: API key, rate limits, unguessable IDs, no user-supplied URLs (upload-only v1), no shell, validate images/frames, cap request sizes, do not log transcript/full caption (log job IDs/stages/errors), Sentry if configured (careful: scrub content), CORS/allowed origins unchanged, no secrets in frontend.
- Cleanup: try/finally around job processing; delete audio/full frames/thumbs after use (or after job completion), keep the result in memory until TTL; sweep temp dirs; handle backend restart (jobs lost; temp cleaned by the OS/sweep). The existing 1-hour sweep can cover temp; add a caption-specific sweep if a separate root is used.

### 5.8 Health/config

- Add `caption_groq_configured` (bool), maybe `caption_asr_model`, `caption_llm_model`, `caption_vision_model` (non-secret) to `/api/health/config`.
- Optionally `/api/health/caption` that returns config status and whether the temp dir is writable, without calling Groq (to avoid cost/rate limits). The daily workflow can remain `/api/health/extract`; add a caption config check if desired.
- Do not put a live inference call in the liveness/health endpoint.

### 5.9 Deployment (Render for now)

- Add `groq` to `requirements.txt`; rebuild/restart the Render service; set `GROQ_API_KEY` and optional config in Render env (not in the repo). `backend/.env.example` gets placeholders.
- The Dockerfile already has ffmpeg/ffprobe; no new system packages for the Groq-only path. If a local faster-whisper fallback is enabled, add the package/model strategy then (and consider image size/memory/free tier).
- The backend is currently on Render; keep the existing tools working. The caption routes are additive. If the host moves later, the same env/code should port; no Render-specific business logic except temp paths/env defaults.
- Free-tier resource caution: 250 MB upload + 30-minute processing + one concurrent job; monitor memory/disk. The existing `/api/clip` uses 500 MB; caption uses 250 MB. If the free tier's disk/RAM is tight, lower the cap or concurrency (configurable).

## 6. Frontend design and implementation

### 6.1 Files

- `frontend/src/app/caption/page.tsx` (new): metadata, layout, copy, `CaptionTool`.
- `frontend/src/components/CaptionTool.tsx` (new) and/or `frontend/src/components/caption/`:
  - `CaptionUpload.tsx` (dropzone/file card/progress)
  - `CaptionOptions.tsx` (length/tone/hashtags/count)
  - `CaptionFramePicker.tsx` (filmstrip/selection/auto-pick/continue)
  - `CaptionProgress.tsx` (steps/status)
  - `CaptionResult.tsx` (editable caption, hashtags, copy/download, transcript, new video)
  - Maybe `CaptionEmpty/Error` states inline.
  - Splitting is optional; one well-structured `CaptionTool.tsx` with small subcomponents is fine. The clipper uses separate components; match that style.
- `frontend/src/lib/config.ts` (modify `NAV_LINKS`), `frontend/src/components/Navbar.tsx` (modify `SHEET_LINKS`), `frontend/src/app/sitemap.ts` (add `/caption`).
- `frontend/src/app/privacy/page.tsx`, `terms/page.tsx` (add sections; see §7).
- `docs/content.md` (add caption copy when building; the plan's copy appendix is the source).
- `docs/legal-posture.md` (update data/provider note; optional but recommended).
- No changes to `Downloader`, `ClipEditor`, `/clip`, `/clean`, or backend download logic. Additive only.

### 6.2 Behavior/state machine

1. Idle: upload dropzone + options (options can be visible before/after upload; simplest: show upload first, then options after file selection, or always show both with generate disabled until a file).
2. User selects a file; client-side checks (type, size); optional metadata duration via a hidden `<video>` element; show file card.
3. User picks length/tone, hashtag toggle/count; `Generate caption` enabled when a file is selected.
4. On generate: ensure upload (if not already), POST job, poll GET every ~2 s. Show progress stages. (Upload could be part of the generate request or a separate step; the API separates them. The frontend can upload immediately after file selection and show upload progress, then generate. Simpler UX: file selected → options → Generate → upload + create job; show "Uploading" then "Processing". The API has upload and job creation; the frontend can do both.)
5. If `needs_frames`: show `CaptionFramePicker` with the manifest; user selects 3/auto-pick and continues; POST frames; poll; resume.
6. If `done`: show result; editable caption; hashtags/copy/download/transcript; `New video`.
7. Errors: map to messages; allow retry (same file/options if possible) or new video; if the job expired/backend restarted, prompt to regenerate.
8. No history: after `New video`, clear state; no storage.

### 6.3 UX details

- Upload: dashed dropzone, icon, file name/size/duration, remove/change, progress bar, accepted formats/limits; click/browse works on mobile; drag/drop desktop; validate size client-side; duration client-side via a temporary video element if possible, otherwise server returns it and show after upload.
- Options: segmented buttons for length, tone cards/segmented, a switch for hashtags, a select for count enabled when on; show a small summary (`Medium · Casual · 5 hashtags`); helper text; disable count when off. Avoid over-engineering; use existing classes.
- Frame picker: a responsive grid/filmstrip of candidate frames with timestamps; selected frames get a lime/cyan ring and check; 3 max; `Auto-pick` chooses 3 (server can pre-select or frontend picks the first 3/middle frames; better: the manifest includes an `auto` suggestion; the frontend can default-select 3 useful frames or the user clicks). Buttons `Use these frames`, `Use transcript only` if allowed, `Back`. Loading state while thumbnails/data URLs are fetched (they can be in the job response; if large, show skeletons). If the user selects fewer/more, show helper text.
- Progress: stage labels + animated bar/indeterminate; aria-live; don't claim 100% before done. If the job is queued/ waiting for concurrency, show `Waiting for a free slot…`.
- Result: two-column on desktop? Keep max-w-3xl single column, maybe a grid for preview + caption on large screens. The page is max-w-3xl; a preview thumbnail/video and caption side by side might exceed; use a card: video preview (max-h) on top, caption textarea below, hashtags chips, actions. Editable textarea (min-h ~160px), character/word count maybe. Hashtags as chips with a copy button; `Copy caption`, `Copy caption + hashtags`, `Download .txt`, `New video`. Transcript in a `<details>` (native, accessible). Note frames used.
- Copy: `navigator.clipboard.writeText` with a fallback (textarea/select + document.execCommand) for local/older browsers; show `Copied!` state temporarily. Download: Blob + `<a download>`; filename based on the video title sanitized + `.txt`.
- Error/loading/empty: clear, non-technical, no raw stack traces; retry/new video; preserve the user's file/options where possible.
- Accessibility: labels/aria, keyboard frame selection (buttons with aria-pressed or radio group), focus management when the picker/result appears, aria-live for status, error association, sufficient contrast, touch targets, 16px inputs, reduced motion.
- Responsive: single column; options wrap; frame picker grid 2-3 columns mobile, 4-6 desktop; result actions stack; sticky generate? Not necessary.
- Analytics/ads: use existing `AdSlot` (leaderboard/in-content) and `ConsentBanner`; no new analytics. The page should be in the sitemap and nav.

### 6.4 Design notes

- Match `/clip`: header eyebrow/H1/body, glass cards, primary lime button, muted text, rounded-2xl, subtle borders, cyan accents for selected/progress, consistent spacing, mobile bottom-sheet nav unchanged.
- Use lucide icons: `Upload`, `Video`, `Sparkles`, `Hashtag`, `Copy`, `Check`, `Download`, `RefreshCw`, `X`, `Frame`/`Image`, `Loader2`/spinner.
- Avoid a different visual language (no clipper's black/white). Use `glass`, `btn-brand`, `tx-muted`, `tx-accent`, `bg-elevated` etc.
- The page should feel useful and clear: what happens, how long it may take, what is/w isn't stored, and how to edit/copy.

## 7. Privacy / policy updates (needed)

Current `/privacy` and `/terms` and `docs/legal-posture.md` describe no accounts/storage and infrastructure sharing. Caption processing adds a real inference-provider step: the uploaded video (or extracted audio/frames), transcript, and prompt/text are sent to Groq (and any fallback provider) to generate the caption. Tickless itself should not persist them, but the provider may process/retention per its terms. The plan should:

- Add a `/privacy` section `Caption processing` (draft):
  - When you use Caption, you upload a video. Tickless extracts audio/frames and sends the necessary audio, images, transcript/text, and request details to its inference provider (Groq) to generate the caption.
  - Tickless does not create an account or store your video/caption in a user history. Temp files are deleted after processing/expiry; job results live in server memory for a short TTL (e.g., 1 hour) and are then lost.
  - The inference provider may process data under its own terms/retention; check/describe Groq's current policy (including whether it uses data for training; state only accurate facts). If a fallback provider is enabled, list it.
  - We do not sell data or share it for advertising; infrastructure providers (Vercel/Render) and the inference provider process data needed to operate the service.
  - Your rights/lawful basis remain as described; contact email.
- Add a `/terms` section `User content / AI processing` (draft):
  - You represent that you have the rights/permission to upload any video you submit to Caption and that your use complies with law/platform terms.
  - Caption uses AI/third-party inference providers; outputs may be imperfect and are not guaranteed; review before publishing.
  - Tickless does not store your uploads/captions in a user history (temp processing only); provider retention applies as described in Privacy.
  - Existing acceptable use/IP/disclaimers apply.
- Update `docs/legal-posture.md`: note the inference provider (Groq) and temp processing; keep "no Tickless storage/history" precise; note legal review.
- Add an in-tool short note: `Uploads are processed temporarily to generate the caption and are not saved by Tickless. Audio/video/frames may be sent to our AI inference provider (Groq). No account or history.`
- This is not legal advice; get review before launch. The user asked to update if needed — these updates are needed for accuracy.
- Do not claim "no data leaves our servers" or "never used for training" unless verified with the provider.

## 8. Environment variables / API keys

**Required (server-side):**

- `GROQ_API_KEY` — free Groq API key. Put it in the backend environment:
  - Local: `backend/.env` (already loaded by `python-dotenv`; add the key there) — **not** the frontend.
  - Production (Render): Render environment variables for the web service.
  - Add a placeholder to `backend/.env.example`: `GROQ_API_KEY=`.
- The founder should not put `GROQ_API_KEY` in `NEXT_PUBLIC_*` or `frontend/.env.local`; those are exposed to the browser. The frontend already uses `NEXT_PUBLIC_API_URL` and optional `NEXT_PUBLIC_API_KEY` (the Tickless key, sent as `X-Tickless-Key`). Add only those/public values there.
- If a fallback provider is enabled later: `GEMINI_API_KEY`, `DEEPGRAM_API_KEY`, etc., server-side only; not needed for the Groq-only path.

**Non-secret caption config (optional; defaults in code):**

- `CAPTION_ASR_MODEL=whisper-large-v3-turbo`
- `CAPTION_LLM_MODEL=...` (decide after the free-tier check; e.g., `openai/gpt-oss-20b`)
- `CAPTION_VISION_MODEL=qwen/qwen3.8-27b`
- `CAPTION_MAX_UPLOAD_MB=250`
- `CAPTION_MAX_MINUTES=30`
- `CAPTION_MAX_CONCURRENT_JOBS=1`
- `CAPTION_JOB_TTL_SECONDS=3600`
- `CAPTION_ASR_MAX_MB=25`
- `CAPTION_TMP_DIR` (optional; default under the existing temp root)
- `CAPTION_...` timeouts/retries if desired.

**Key/verification steps for the founder:**

1. Create a Groq account/API key (free tier; check the dashboard for spend/rate limits).
2. Add `GROQ_API_KEY` to `backend/.env` locally (and to Render env when deployed). Do not commit `.env`; ensure `.gitignore` covers it.
3. Tell me when it's set (and, if you want fallbacks, which provider keys).
4. I'll run a small live verification: ASR a short audio (<25 MB), one vision call with 3 images, one LLM call; confirm free/cost/rate limits. If Groq's free tier doesn't cover it, I'll propose/fall back per §5.5 before building the full flow.
5. Test locally with a short speech video and a low-speech video, then push. (The user said they'll add keys to env.local; clarify: Groq key → backend env; frontend env only public values/Tickless key.)

## 9. Files to create/modify (inventory)

**Docs**

- `docs/caption-tool-plan.md` — this document (new).
- `docs/README.md` — add an index row for the caption plan; bump last updated.
- `docs/content.md` — add the caption page strings when building (plan appendix is the source); reconcile with code.
- `docs/legal-posture.md` — add the inference-provider/temp-processing note (recommended).
- `docs/caption-tool-plan.md` should be updated after the free-tier verification with actual model/limit decisions.

**Backend**

- `backend/caption.py` (new) — job store/manager, upload/park reuse, FFmpeg audio/frames, ASR/vision/LLM adapters, speech analysis, caption/hashtag logic, cleanup.
- `backend/main.py` (modify) — import/routes `/api/caption/upload`, `/api/caption/jobs`, `GET /api/caption/jobs/{id}`, `POST /api/caption/jobs/{id}/frames`, optional cancel; maybe `/api/health/caption`; `/api/health/config` flags; startup sweep/thread management.
- `backend/requirements.txt` (modify) — add `groq` (and any fallback packages later; `httpx`/`python-multipart` already present).
- `backend/.env.example` (modify) — add `GROQ_API_KEY` placeholder + caption config comments.
- `backend/tests/test_caption.py` (new) — mocked providers/ffmpeg; upload/job/frame resume/options/limits/cleanup/error paths; no live network in CI; no secrets.
- `backend/Dockerfile`, `backend/start.sh` — no change for Groq-only; if local faster-whisper fallback, revisit. (The image installs requirements at build; ensure the Groq package is included.)
- No changes to `extractor.py`, `clipper.py` logic except possibly shared helpers/root/TTL; keep `/clip` and download behavior unchanged.

**Frontend**

- `frontend/src/app/caption/page.tsx` (new).
- `frontend/src/components/CaptionTool.tsx` (new) and/or `frontend/src/components/caption/*.tsx` (upload/options/progress/frame picker/result/transcript).
- `frontend/src/lib/config.ts` (modify `NAV_LINKS` add `/caption`).
- `frontend/src/components/Navbar.tsx` (modify `SHEET_LINKS` add Caption).
- `frontend/src/app/sitemap.ts` (add `/caption`).
- `frontend/src/app/privacy/page.tsx`, `terms/page.tsx` (add sections per §7; update dates).
- `frontend/.env.example` (modify only if a new public var is truly needed; ideally no new public var — Groq key stays server-side. `NEXT_PUBLIC_API_URL`/`NEXT_PUBLIC_API_KEY` remain as they are.)
- No changes to `Downloader`, `ClipEditor`, `/clip`, `/clean`, or their logic.

**Tests/CI**

- Backend tests as above; existing tests must stay green.
- Frontend `pnpm lint`, `pnpm build`; maybe add a page/component test if the repo has testing (it likely doesn't; use build/lint/manual).
- CI: existing backend/frontend/docker jobs; caption tests mocked; do not put the Groq key in CI. The Docker smoke should not require Groq; test that the app boots and the caption endpoints return auth/config errors appropriately, or skip live provider calls.
- Manual local end-to-end before push: speech video (caption/hashtags/length/tone), low-speech video (frame picker/vision), hashtags off, limits/errors, mobile, copy/download, no persistence, existing tools still work.

## 10. Build phases (after approval)

**Status:** all six phases were completed for the v1 build on 2026-12-31, except the optional faster-whisper spike (Groq hosted ASR was used instead) and link mode/languages/6+ frames, which remain post-build. See §0 for the verification record.

1. **Plan/keys/verification:** finalize this doc; add `GROQ_API_KEY` locally; run free-tier verification (ASR/vision/LLM small calls); choose models; record results/fallbacks. [This turn: plan doc + docs index.]
2. **Backend core:** `caption.py` upload/job store/ASR/speech analysis with mocked/real providers; `/api/caption/upload`, `/api/caption/jobs`, GET; tests; `/api/health/config` flags; run local tests.
3. **Frames + caption:** frame manifest/picker API, vision, caption/hashtag generation, job resume/cleanup/limits; tests; live short-video test (speech + low speech).
4. **Frontend:** page/components/options/frame picker/result/copy/download; nav/footer/sitemap; design/build/lint; manual mobile/desktop.
5. **Privacy/terms + final test:** update pages/legal posture/content; test limits/errors/retention/no regression; CI; fix; push only after local success. (The founder wants local test before push.)
6. **Post-build:** update this plan status/CHANGELOG; optionally add link/home entry; later link mode/languages/6+ frames/platform hashtags.

## 11. Acceptance criteria / verification

- **Backend tests:** upload validation (size/type/duration), job creation, ASR with mocked provider, speech-sufficient → done, speech-thin → needs_frames + manifest, frame selection → vision → caption/hashtags, hashtags off/count, invalid options/frames, cleanup/no Supabase writes, job expiry/cancel, concurrency/rate limits, no key leakage.
- **Live local test:** short video with speech → caption length/tone/hashtags correct-ish, copy/download; low-speech video → frame picker → 3 frames → caption reflects visuals; hashtags off; a 30-min/250MB boundary test (or a large synthetic file) → clear 413; unsupported format/corrupt file; provider failure (simulate/invalid key) → friendly error/retry; mobile layout; no console errors.
- **Free-tier test:** Groq ASR/vision/LLM calls succeed within the free tier/limits; record cost/limits; if not free, fallback configured/approved. No paid surprise.
- **Privacy:** temp files/jobs cleaned/TTL; no Supabase rows/user history; provider transmission disclosed; pages updated.
- **No regressions:** `/api/extract`, `/api/download`, `/api/clip`, `/clean` continue to work; existing tests/CI green; frontend build/lint green.
- **Key hygiene:** `GROQ_API_KEY` not in the frontend bundle; grep the built bundle for the key/`GROQ_`; `.env` not committed.
- **Push only after local test** (founder's requirement); CI green.

## 12. Risks / open questions / notes

- **Groq free-tier reality:** the docs show free-tier audio limits and per-token/hour pricing for models; confirm which LLM/vision models and quotas are free and whether any billing applies. If not free, use fallbacks or ask the founder before enabling paid. This is the biggest unknown for the "no money" constraint.
- **Groq vision 3-image limit:** v1 uses 3 frames. If the user wants more, implement multiple requests/later; don't silently exceed the API limit.
- **ASR 25 MB/request:** 30 min at 64 kbps mono ≈14 MB, so the stated caps fit; verify with real files and implement chunking/re-encode fallback if needed.
- **Speech heuristic:** tune thresholds; always provide a manual frame path/error; test varied accents/background noise/music.
- **Model output:** captions can be wrong/hallucinated; UI should encourage review; prompts/guardrails reduce but don't eliminate. Visual description quality depends on frames; 3 frames may miss context — allow more later.
- **Free tier rate limits/concurrency:** one job at a time on the free host; queue users; long videos take longer; set expectations/UI.
- **Temp-only/in-memory:** job lost on restart; no history; users should copy/download; the UI should not imply saved history. If the founder later wants history, that changes the privacy/account model.
- **Privacy/legal:** provider retention/training terms must be verified; update pages/legal posture; legal review recommended. The current "we keep nothing" phrasing needs the provider nuance.
- **English only:** non-English audio may transcribe poorly; later language selection/translation.
- **Upload-only:** link mode later reuses the existing download/clip flow; not in v1. The current YouTube egress/429 issue does not affect upload-only caption generation (but link mode would inherit it later).
- **Render free tier:** 250 MB/30 min/one concurrent job; monitor disk/RAM; if too tight, lower caps or concurrency; the platform move later should not require code changes.
- **Open questions for the founder:** confirm length/tone/hashtag-count options (plan proposes Short/Medium/Long; Professional/Casual/Bold & hype/Playful; 3/5/8/10/15), whether 3 frames is enough (or 6 via two Groq calls), whether they want a "Use transcript only" option, and the final privacy wording/legal review. Also confirm where they will add the Groq key (backend env, not frontend public) and whether they have a sample speech/low-speech video for testing.

## 13. Copy appendix (exact strings for the page)

Use these in `docs/content.md`/components when building. Placeholder product name is Tickless.

- Meta title: `Caption - AI video captions for Tickless`
- Meta description: `Upload a video and get an editable caption with optional hashtags. English only, upload-only, temp-only. Free to try.`
- Eyebrow: `Caption any video`
- H1: `Turn any video into a caption that fits.`
- Intro: `Upload a video, choose a length and tone, and tell us whether you want hashtags. We'll read the audio — and a few frames when there isn't enough speech — and give you a caption you can edit and copy. English only for now. Nothing is stored.`
- How it works: as in §4.2.
- Upload label: `Select a video (max 250 MB, 30 minutes)`
- Dropzone: `Drag & drop your video` / `or click to browse`
- Upload help: `Accepted: MP4, MOV, WebM, MKV. The video is processed temporarily and deleted after the job.`
- Options: `Caption style`; `Length`; `Short`/`Medium`/`Long`; length helper: `Short: one punchy line. Medium: a few sentences. Long: a fuller story.`; `Tone`; `Professional`/`Casual`/`Bold & hype`/`Playful`; tone helper: `Choose the voice that fits the video.`; `Include hashtags` toggle; when on: `How many hashtags?` `3`/`5`/`8`/`10`/`15`; hashtag helper: `Relevant hashtags are added to the caption. You can still copy the caption alone.`
- Generate: `Generate caption`
- Generate helper: `Upload only for now. Link support comes later.`
- Processing: `Writing your caption`; steps `Extracting audio`, `Transcribing`, `Checking the speech` or `Looking at your frames`, `Writing the caption`, `Finishing`; queued: `Waiting for a free slot…`
- Frame picker: `This video has little speech`; `Add a few frames so the caption can reflect what's happening. Select 3 frames.`; buttons `Auto-pick`, `Use these frames`, `Use transcript only` (if available), `Back`; helper: `Frames are temporary and are deleted with the job. You can continue without frames if the transcript is enough.`; limit helper: `Select up to 3 frames.`
- Result: `Your caption`; `Caption` (textarea); `Hashtags` (if any); buttons `Copy caption`, `Copy caption + hashtags`, `Copy hashtags`, `Download .txt`, `New video`; transcript `Transcript`; frames note `Used 3 frames for context.`; privacy note `Your video and caption are not saved. They are processed temporarily and deleted.`
- Errors: 
  - `This file is too large (max 250 MB).`
  - `This video is too long (max 30 minutes).`
  - `Unsupported file type. Try MP4, MOV, WebM, or MKV.`
  - `We couldn't read that video. Try another file.`
  - `This video has no usable speech or frames. Add frames or try a different video.`
  - `Something went wrong while generating this caption. Try again.`
  - `Too many requests. Please wait a moment and try again.`
  - `This caption session expired. Please generate it again.`
- Footer note: `Upload-only, English-only for now. Captions are generated by AI; review them before publishing.`
- Privacy microcopy: `Uploads are processed temporarily to generate the caption and are not saved by Tickless. Audio/video/frames may be sent to our AI inference provider (Groq). No account or history.`