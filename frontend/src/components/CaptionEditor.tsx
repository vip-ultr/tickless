"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  Copy,
  Download,
  Image as ImageIcon,
  Loader2,
  RotateCcw,
  Sparkles,
  Upload,
  Video,
} from "lucide-react";
import { API_URL } from "@/lib/config";

// ─── types ──────────────────────────────────────────────────────────────────

type Length = "short" | "medium" | "long";
type Tone = "professional" | "casual" | "bold" | "playful";

type Options = {
  length: Length;
  tone: Tone;
  includeHashtags: boolean;
  hashtagCount: number;
};

type Frame = {
  index: number;
  timestamp: number;
  data_url: string;
};

type CaptionJob = {
  job_id: string;
  status: "queued" | "processing" | "needs_frames" | "done" | "error" | "canceled";
  stage: string;
  progress: number;
  filename?: string;
  title?: string;
  duration_seconds: number | null;
  has_audio: boolean;
  transcript: string | null;
  speech_ratio: number | null;
  word_count: number | null;
  frames: Frame[];
  frames_used: number[];
  caption: string | null;
  hashtags: string[] | null;
  error: string | null;
  retryable: boolean;
};

type Phase = "upload" | "running" | "frames" | "done" | "error";

// ─── constants / helpers ────────────────────────────────────────────────────

const MAX_BYTES = 250 * 1024 * 1024;
const MAX_MINUTES = 30;
const POLL_MS = 2000;
const CAPTION_MIN_WORDS = 5;
const CAPTION_MIN_RATIO = 0.08;

const LENGTH_OPTIONS: Array<{ value: Length; label: string; hint: string }> = [
  { value: "short", label: "Short", hint: "One punchy line, 20–30 words." },
  { value: "medium", label: "Medium", hint: "Two or three sentences, 30–60 words." },
  { value: "long", label: "Long", hint: "Three to five sentences, 60–110 words." },
];

const TONE_OPTIONS: Array<{ value: Tone; label: string }> = [
  { value: "professional", label: "Professional" },
  { value: "casual", label: "Casual" },
  { value: "bold", label: "Bold & hype" },
  { value: "playful", label: "Playful" },
];

const HASHTAG_COUNTS = [3, 5, 8, 10, 15];

const STAGE_COPY: Record<string, string> = {
  queued: "Starting…",
  extracting_audio: "Pulling the audio…",
  transcribing: "Transcribing the speech…",
  analyzing: "Checking how much speech there is…",
  vision: "Reading your chosen frames…",
  writing: "Writing your caption…",
  frames: "Choose a few frames to continue.",
  done: "Done",
};

function fmtTime(seconds: number | null): string {
  if (!seconds || !Number.isFinite(seconds)) return "0:00";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function fmtBytes(bytes: number): string {
  if (!bytes) return "0 MB";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function fmtElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function safeStem(name: string): string {
  const stem = name.replace(/\.[^.]+$/, "").replace(/[^\w\- ]+/g, " ").trim();
  return stem.slice(0, 80) || "caption";
}

// ─── component ──────────────────────────────────────────────────────────────

export function CaptionEditor() {
  const key = process.env.NEXT_PUBLIC_API_KEY || "";
  const authHeaders: Record<string, string> = key ? { "X-Tickless-Key": key } : {};

  const [file, setFile] = useState<File | null>(null);
  const [uploadMeta, setUploadMeta] = useState<{
    filename: string;
    duration_seconds: number;
    size_bytes: number;
  } | null>(null);
  const [uploadToken, setUploadToken] = useState<string | null>(null);

  const [options, setOptions] = useState<Options>({
    length: "medium",
    tone: "casual",
    includeHashtags: false,
    hashtagCount: 5,
  });

  const [jobId, setJobId] = useState<string | null>(null);
  const [pollNonce, setPollNonce] = useState(0);
  const [job, setJob] = useState<CaptionJob | null>(null);
  const [phase, setPhase] = useState<Phase>("upload");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [copied, setCopied] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const copiedTimer = useRef<number | null>(null);
  const objectUrlRef = useRef<string | null>(null);

  // ── polling ──────────────────────────────────────────────────────────────
  // The job lives in memory on the server; poll until it reaches a terminal
  // state or needs frames. A backend restart loses jobs by design (no
  // history), so a 404 is a clear "start over" rather than a retry loop.
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      try {
        const res = await fetch(`${API_URL}/api/caption/jobs/${jobId}`, { headers: authHeaders });
        if (cancelled) return;
        if (res.status === 404) {
          setError("This caption job expired or is no longer available. Please try again.");
          setPhase("error");
          return;
        }
        if (!res.ok) throw new Error("Could not read the job status.");
        const data = (await res.json()) as CaptionJob;
        if (cancelled) return;
        setJob(data);
        if (data.status === "done") {
          setPhase("done");
          return;
        }
        if (data.status === "error") {
          setError(data.error || "Something went wrong while writing the caption. Please try again.");
          setPhase("error");
          return;
        }
        if (data.status === "needs_frames") {
          setSelected([]);
          setPhase("frames");
          return;
        }
        timer = window.setTimeout(poll, POLL_MS);
      } catch {
        if (!cancelled) {
          setError("Lost connection while checking the job. Check your connection and try again.");
          setPhase("error");
        }
      }
    }

    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
    // authHeaders is rebuilt each render; `key` changes only if the public key
    // changes, and jobId/pollNonce drive every start/restart of polling.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, pollNonce, key]);

  // ── elapsed timer ────────────────────────────────────────────────────────
  useEffect(() => {
    if (phase !== "running" && phase !== "frames") return;
    const t = window.setInterval(() => setElapsed((e) => e + 1), 1000);
    return () => window.clearInterval(t);
  }, [phase, jobId]);

  useEffect(() => {
    return () => {
      if (copiedTimer.current) window.clearTimeout(copiedTimer.current);
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
    };
  }, []);

  // ── actions ──────────────────────────────────────────────────────────────

  function chooseFile(next: File | null) {
    if (!next) return;
    if (next.size === 0) {
      setError("That file is empty. Choose a video file.");
      return;
    }
    if (next.size > MAX_BYTES) {
      setError("That file is too large. The limit is 250 MB.");
      return;
    }
    const looksVideo = next.type.startsWith("video/") || /\.(mp4|mov|webm|mkv)$/i.test(next.name);
    if (!looksVideo) {
      setError("Please upload an MP4, MOV, WebM, or MKV video.");
      return;
    }

    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
    const url = URL.createObjectURL(next);
    objectUrlRef.current = url;
    setError(null);
    setCopied(false);
    setFile(next);
    setUploadMeta(null);
    setUploadToken(null);
    setJob(null);
    setJobId(null);
    setSelected([]);
    setPhase("upload");
    void uploadFile(next);
  }

  async function uploadFile(next: File) {
    setBusy("uploading");
    setError(null);
    try {
      const form = new FormData();
      form.append("file", next);
      const res = await fetch(`${API_URL}/api/caption/upload`, {
        method: "POST",
        headers: authHeaders,
        body: form,
      });
      const data = (await res.json().catch(() => ({}))) as {
        upload_token?: string;
        filename?: string;
        duration_seconds?: number;
        size_bytes?: number;
        detail?: string;
      };
      if (!res.ok || !data.upload_token) {
        throw new Error(data.detail || "Upload failed. Please try again.");
      }
      setUploadToken(data.upload_token);
      setUploadMeta({
        filename: data.filename || next.name,
        duration_seconds: data.duration_seconds ?? 0,
        size_bytes: data.size_bytes ?? next.size,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  async function startJob() {
    if (!uploadToken || busy) return;
    setBusy("creating");
    setElapsed(0);
    setError(null);
    try {
      const res = await fetch(`${API_URL}/api/caption/jobs`, {
        method: "POST",
        headers: { ...authHeaders, "Content-Type": "application/json" },
        body: JSON.stringify({
          upload_token: uploadToken,
          filename: file?.name,
          length: options.length,
          tone: options.tone,
          include_hashtags: options.includeHashtags,
          hashtag_count: options.includeHashtags ? options.hashtagCount : 0,
        }),
      });
      const data = (await res.json().catch(() => ({}))) as { job_id?: string; detail?: string };
      if (!res.ok || !data.job_id) {
        throw new Error(data.detail || "Could not start the caption. Please try again.");
      }
      setJobId(data.job_id);
      setPollNonce((n) => n + 1);
      setJob(null);
      setSelected([]);
      setPhase("running");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the caption. Please try again.");
      setPhase("error");
    } finally {
      setBusy(null);
    }
  }

  async function submitFrames(transcriptOnly: boolean) {
    if (!jobId || busy) return;
    if (!transcriptOnly && (selected.length < 1 || selected.length > 3)) {
      setError("Choose between 1 and 3 frames.");
      return;
    }
    setBusy("frames");
    setElapsed(0);
    setError(null);
    try {
      const res = await fetch(`${API_URL}/api/caption/jobs/${jobId}/frames`, {
        method: "POST",
        headers: { ...authHeaders, "Content-Type": "application/json" },
        body: JSON.stringify({
          frame_indices: transcriptOnly ? [] : selected,
          transcript_only: transcriptOnly,
        }),
      });
      const data = (await res.json().catch(() => ({}))) as CaptionJob & { detail?: string };
      if (!res.ok) throw new Error(data.detail || "Could not use those frames. Try again.");
      setJob(data);
      setPollNonce((n) => n + 1);
      setPhase("running");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not use those frames. Try again.");
    } finally {
      setBusy(null);
    }
  }

  function retry() {
    if (!uploadToken) {
      reset();
      return;
    }
    setJob(null);
    setJobId(null);
    setError(null);
    setSelected([]);
    startJob();
  }

  function reset() {
    if (copiedTimer.current) window.clearTimeout(copiedTimer.current);
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
    setFile(null);
    setUploadMeta(null);
    setUploadToken(null);
    setJob(null);
    setJobId(null);
    setSelected([]);
    setCopied(false);
    setError(null);
    setBusy(null);
    setElapsed(0);
    setPhase("upload");
  }

  function toggleFrame(index: number) {
    setSelected((prev) =>
      prev.includes(index)
        ? prev.filter((i) => i !== index)
        : prev.length >= 3
          ? prev
          : [...prev, index].sort((a, b) => a - b),
    );
  }

  async function copyCaption() {
    if (!job?.caption) return;
    const text = [
      job.caption,
      ...(job.hashtags && job.hashtags.length ? ["", job.hashtags.join(" ")] : []),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      if (copiedTimer.current) window.clearTimeout(copiedTimer.current);
      copiedTimer.current = window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Copying is blocked by the browser. Select the caption and copy it manually.");
    }
  }

  function downloadCaption() {
    if (!job?.caption) return;
    const text = [
      job.caption,
      ...(job.hashtags && job.hashtags.length ? ["", job.hashtags.join(" ")] : []),
    ].join("\n");
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${safeStem(job.title || file?.name || "caption")}-caption.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ── derived ──────────────────────────────────────────────────────────────

  const frames = job?.frames ?? [];
  const transcriptUsable =
    (job?.word_count ?? 0) >= CAPTION_MIN_WORDS && (job?.speech_ratio ?? 0) >= CAPTION_MIN_RATIO;
  const stageCopy =
    phase === "frames" ? "Choose up to 3 frames to continue." : STAGE_COPY[job?.stage ?? "queued"] ?? "Working…";

  // ── render ───────────────────────────────────────────────────────────────

  return (
    <div className="w-full space-y-5">
      {phase === "upload" && (
        <div className="glass rounded-2xl p-5">
          {!file ? (
            <label
              onDragOver={(e) => {
                e.preventDefault();
              }}
              onDrop={(e) => {
                e.preventDefault();
                chooseFile(e.dataTransfer.files?.[0] ?? null);
              }}
              className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-[var(--glass-border)] px-6 py-10 text-center transition-colors hover:border-[var(--brand-primary)]"
            >
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[oklch(0.78_0.16_195_/_0.15)]">
                <Upload size={22} className="tx-accent" />
              </span>
              <span className="mt-4 text-sm font-semibold">Upload a video</span>
              <span className="mt-1 max-w-sm text-xs tx-muted">
                MP4, MOV, WebM, or MKV. Up to 250 MB and 30 minutes. We&apos;ll take it from here.
              </span>
              <input
                type="file"
                accept="video/mp4,video/quicktime,video/webm,video/x-matroska,.mp4,.mov,.webm,.mkv"
                className="sr-only"
                onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
              />
            </label>
          ) : (
            <>
              <div className="flex items-start gap-4">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[oklch(0.78_0.16_195_/_0.15)]">
                  <Video size={20} className="tx" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{file.name}</p>
                  <p className="mt-1 text-xs tx-muted">
                    {uploadMeta
                      ? `${fmtTime(uploadMeta.duration_seconds)} · ${fmtBytes(uploadMeta.size_bytes)}`
                      : fmtBytes(file.size)}{" "}
                    · up to {MAX_MINUTES} minutes
                  </p>
                </div>
                <button
                  type="button"
                  onClick={reset}
                  className="shrink-0 text-xs tx-muted hover:tx"
                >
                  Change video
                </button>
              </div>

              <div className="mt-5 space-y-5">
                <fieldset>
                  <legend className="text-xs font-semibold uppercase tracking-wider tx-muted">
                    Caption length
                  </legend>
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    {LENGTH_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setOptions((o) => ({ ...o, length: opt.value }))}
                        aria-pressed={options.length === opt.value}
                        className={`rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
                          options.length === opt.value
                            ? "btn-brand"
                            : "glass tx-muted hover:tx"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <p className="mt-2 text-xs tx-muted">
                    {LENGTH_OPTIONS.find((o) => o.value === options.length)?.hint}
                  </p>
                </fieldset>

                <fieldset>
                  <legend className="text-xs font-semibold uppercase tracking-wider tx-muted">
                    Tone
                  </legend>
                  <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {TONE_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setOptions((o) => ({ ...o, tone: opt.value }))}
                        aria-pressed={options.tone === opt.value}
                        className={`rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
                          options.tone === opt.value
                            ? "btn-brand"
                            : "glass tx-muted hover:tx"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <div className="flex flex-col gap-4 rounded-xl border border-[var(--glass-border)] p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="text-sm font-medium">Hashtags</p>
                    <p className="mt-1 text-xs tx-muted">
                      Add a few relevant tags to the end of the caption.
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <label className="flex items-center gap-3">
                      <input
                        type="checkbox"
                        className="sr-only"
                        checked={options.includeHashtags}
                        onChange={(e) =>
                          setOptions((o) => ({ ...o, includeHashtags: e.target.checked }))
                        }
                      />
                      <span
                        aria-hidden="true"
                        className={`relative h-6 w-11 rounded-full transition-colors ${
                          options.includeHashtags
                            ? "bg-[var(--brand-primary)]"
                            : "bg-[var(--glass-border)]"
                        }`}
                      >
                        <span
                          className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-transform ${
                            options.includeHashtags ? "left-[22px]" : "left-0.5"
                          }`}
                        />
                      </span>
                      <span className="text-sm font-medium">On</span>
                    </label>
                    <select
                      value={options.hashtagCount}
                      disabled={!options.includeHashtags}
                      onChange={(e) =>
                        setOptions((o) => ({ ...o, hashtagCount: Number(e.target.value) }))
                      }
                      aria-label="Number of hashtags"
                      className="rounded-lg border border-[var(--glass-border)] bg-[var(--bg-elevated)] px-3 py-2 text-sm tabular-nums disabled:opacity-50"
                    >
                      {HASHTAG_COUNTS.map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>

              <p className="mt-4 text-xs tx-muted">
                {uploadToken
                  ? "Uploaded. Pick your length, tone, and hashtags, then generate."
                  : busy === "uploading"
                    ? "Uploading your video…"
                    : "Upload failed. Choose another video."}
              </p>

              <button
                type="button"
                onClick={startJob}
                disabled={!uploadToken || busy !== null}
                className="btn-brand mt-3 flex w-full items-center justify-center gap-2 rounded-xl px-6 py-3 font-semibold disabled:cursor-not-allowed disabled:opacity-70"
              >
                {busy === "creating" ? (
                  <>
                    <Loader2 size={18} className="animate-spin" /> Starting your caption…
                  </>
                ) : (
                  <>
                    <Sparkles size={18} /> Generate caption
                  </>
                )}
              </button>
            </>
          )}

          {error && <ErrorBox message={error} />}
        </div>
      )}

      {(phase === "running" || phase === "frames") && (
        <div className="glass rounded-2xl p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="min-w-0 truncate text-sm font-medium">
              {file?.name || job?.title || "Video"}
            </p>
            <span className="text-xs tabular-nums tx-muted">
              {phase === "frames" ? "Waiting for your choice" : `Working ${fmtElapsed(elapsed)}`}
            </span>
          </div>

          {phase === "frames" ? (
            <FramesPanel
              frames={frames}
              selected={selected}
              busy={busy === "frames"}
              transcriptUsable={transcriptUsable}
              onToggle={toggleFrame}
              onSubmit={(transcriptOnly) => submitFrames(transcriptOnly)}
              error={error}
            />
          ) : (
            <>
              <div className="mt-4">
                <div className="flex items-center justify-between gap-3 text-xs tx-muted">
                  <span>{stageCopy}</span>
                  <span className="tabular-nums">{job?.progress ?? 0}%</span>
                </div>
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--glass-border)]">
                  <div
                    className="h-full rounded-full bg-[var(--brand-primary)] transition-all"
                    style={{ width: `${job?.progress ?? 0}%` }}
                  />
                </div>
              </div>
              <p className="mt-4 text-xs tx-muted">
                Your video stays on our server only while the job runs. The result lives in
                memory for up to an hour, then disappears. No account, no history.
              </p>
              {error && <div className="mt-4"><ErrorBox message={error} /></div>}
            </>
          )}

          <button
            type="button"
            onClick={reset}
            className="mt-4 text-xs tx-muted hover:tx"
          >
            Cancel and choose another video
          </button>
        </div>
      )}

      {phase === "done" && job?.caption && (
        <ResultCard job={job} copied={copied} onCopy={copyCaption} onDownload={downloadCaption} onReset={reset} />
      )}

      {phase === "error" && error && (
        <div className="glass rounded-2xl p-5">
          <ErrorBox message={error} onRetry={uploadToken ? retry : reset} />
          <button type="button" onClick={reset} className="mt-3 text-xs tx-muted hover:tx">
            Start over
          </button>
        </div>
      )}
    </div>
  );
}

// ─── subcomponents ──────────────────────────────────────────────────────────

function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="mt-4 rounded-xl border-l-2 border-[var(--danger)] bg-[oklch(0.7_0.12_25_/_0.08)] p-4">
      <div className="flex items-start gap-3">
        <AlertCircle size={18} className="mt-0.5 shrink-0 text-[var(--danger)]" />
        <div className="min-w-0">
          <p className="text-sm tx">{message}</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 text-xs font-semibold underline underline-offset-2 hover:tx"
            >
              Try again
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function FramesPanel({
  frames,
  selected,
  busy,
  transcriptUsable,
  onToggle,
  onSubmit,
  error,
}: {
  frames: Frame[];
  selected: number[];
  busy: boolean;
  transcriptUsable: boolean;
  onToggle: (index: number) => void;
  onSubmit: (transcriptOnly: boolean) => void;
  error: string | null;
}) {
  return (
    <div className="mt-4">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[oklch(0.78_0.16_195_/_0.15)]">
          <ImageIcon size={16} className="tx-accent" />
        </span>
        <div>
          <p className="text-sm font-semibold">This video has little speech.</p>
          <p className="mt-1 text-xs tx-muted">
            Choose up to 3 moments and we&apos;ll read what&apos;s visible. You can also write
            from the transcript alone when it has enough words.
          </p>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
        {frames.map((frame) => {
          const isSelected = selected.includes(frame.index);
          return (
            <button
              key={frame.index}
              type="button"
              onClick={() => onToggle(frame.index)}
              aria-pressed={isSelected}
              disabled={busy}
              className={`group relative overflow-hidden rounded-xl border-2 text-left transition-colors disabled:opacity-60 ${
                isSelected
                  ? "border-[var(--brand-primary)]"
                  : "border-[var(--glass-border)] hover:border-[var(--brand-primary)]/60"
              }`}
            >
              {/* Data-URL thumbnail: no remote optimizer or fixed size needed. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={frame.data_url}
                alt={`Frame ${frame.index + 1} at ${fmtTime(frame.timestamp)}`}
                className="aspect-video w-full object-cover"
              />
              <span className="absolute left-2 top-2 rounded-md bg-black/65 px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-white">
                {fmtTime(frame.timestamp)}
              </span>
              {isSelected && (
                <span className="absolute right-2 top-2 flex h-5 w-5 items-center justify-center rounded-full bg-[var(--brand-primary)] text-[var(--text-on-brand)]">
                  <Check size={12} strokeWidth={3} />
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs tx-muted">
          {selected.length}/3 selected
          {selected.length === 3 ? " · maximum reached" : ""}
        </p>
        <div className="flex flex-wrap gap-2">
          {transcriptUsable && (
            <button
              type="button"
              onClick={() => onSubmit(true)}
              disabled={busy}
              className="glass flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
            >
              Use transcript only
            </button>
          )}
          <button
            type="button"
            onClick={() => onSubmit(false)}
            disabled={busy || selected.length === 0}
            className="btn-brand flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
          >
            {busy ? (
              <>
                <Loader2 size={16} className="animate-spin" /> Reading frames…
              </>
            ) : (
              <>
                <Sparkles size={16} /> Use selected frames
              </>
            )}
          </button>
        </div>
      </div>

      {error && <div className="mt-4"><ErrorBox message={error} /></div>}
    </div>
  );
}

function ResultCard({
  job,
  copied,
  onCopy,
  onDownload,
  onReset,
}: {
  job: CaptionJob;
  copied: boolean;
  onCopy: () => void;
  onDownload: () => void;
  onReset: () => void;
}) {
  return (
    <div className="glass rounded-2xl p-5 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider tx-accent">Your caption</p>
          <p className="mt-1 truncate text-xs tx-muted">
            {job.title || job.filename || "Video"} · AI-written, please review before publishing
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onCopy}
            className="glass flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold"
          >
            {copied ? <Check size={16} /> : <Copy size={16} />}
            {copied ? "Copied" : "Copy"}
          </button>
          <button
            type="button"
            onClick={onDownload}
            className="glass flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold"
          >
            <Download size={16} /> Download
          </button>
        </div>
      </div>

      <p className="mt-5 whitespace-pre-wrap text-base leading-relaxed tx">{job.caption}</p>

      {job.hashtags && job.hashtags.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {job.hashtags.map((tag) => (
            <span
              key={tag}
              className="rounded-full border border-[var(--glass-border)] bg-[oklch(0.78_0.16_195_/_0.10)] px-3 py-1 text-sm tx"
            >
              {tag}
            </span>
          ))}
        </div>
      )}

      <div className="mt-6 flex flex-col gap-3 border-t border-[var(--glass-border)] pt-5 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs tx-muted">
          {job.hashtags && job.hashtags.length > 0
            ? `Hashtags: ${job.hashtags.join(" ")}`
            : "No hashtags requested."}{" "}
          The video and transcript are deleted after the job; results live in memory for up to
          an hour.
        </p>
        <button
          type="button"
          onClick={onReset}
          className="flex items-center gap-2 rounded-xl border border-[var(--glass-border)] px-4 py-2.5 text-sm font-semibold"
        >
          <RotateCcw size={16} /> Caption another video
        </button>
      </div>
    </div>
  );
}