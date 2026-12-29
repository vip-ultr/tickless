"use client";

import { useRef, useState } from "react";
import { Download, ClipboardPaste, Loader2, Music, ListChecks, X } from "lucide-react";
import { motion } from "framer-motion";
import { API_URL } from "@/lib/config";
import { AdSlot } from "./AdSlot";

type Result = {
  title: string;
  author: string;
  duration: number | null;
  thumbnail: string | null;
  video_url: string | null;
  audio_url: string | null;
  height: number | null;
  platform?: "tiktok" | "instagram" | "youtube";
  gallery?: string[];
  gallery_types?: string[];
  photo_urls?: string[];
};

type State =
  | { kind: "idle" }
  | { kind: "loading"; slow: boolean }
  | { kind: "done"; data: Result }
  | { kind: "error"; message: string };

export function Downloader() {
  const [url, setUrl] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const slowTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  async function paste() {
    try {
      const text = await navigator.clipboard.readText();
      if (text) setUrl(text.trim());
    } catch {
      /* clipboard blocked; user can type */
    }
  }

  async function extract(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setState({ kind: "loading", slow: false });
    // If the free backend is cold, warn after 3s.
    slowTimer.current = setTimeout(
      () => setState((s) => (s.kind === "loading" ? { kind: "loading", slow: true } : s)),
      3000,
    );
    try {
      const doExtract = () =>
        fetch(`${API_URL}/api/extract`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(process.env.NEXT_PUBLIC_API_KEY
              ? { "X-Tickless-Key": process.env.NEXT_PUBLIC_API_KEY }
              : {}),
          },
          body: JSON.stringify({ url: url.trim() }),
        });

      let res = await doExtract();
      // 503 = the Instagram extractor is spinning up on the free tier. It
      // takes ~25s to boot, so wait and retry once automatically instead of
      // making the user click again.
      if (res.status === 503) {
        setState({ kind: "loading", slow: true });
        await new Promise((r) => setTimeout(r, 30000));
        res = await doExtract();
      }
      const body = await res.json();
      if (!res.ok) {
        setState({ kind: "error", message: body.detail || "Something went wrong on our side. Give it another try in a moment." });
        return;
      }
      setState({ kind: "done", data: body });
    } catch {
      setState({ kind: "error", message: "Something went wrong on our side. Give it another try in a moment." });
    } finally {
      if (slowTimer.current) clearTimeout(slowTimer.current);
    }
  }

  function reset() {
    setUrl("");
    setState({ kind: "idle" });
  }

  return (
    <div className="w-full">
      {/* Input */}
      <form onSubmit={extract} className="glass rounded-2xl p-2 md:flex md:items-center md:gap-2">
        <div className="flex flex-1 items-center gap-2 px-3">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            aria-label="TikTok, Instagram or YouTube link"
            placeholder="Paste your TikTok, Instagram or YouTube link"
            style={{ color: "var(--text-primary)", caretColor: "var(--brand-primary)" }}
            className="w-full bg-transparent py-3 font-mono text-sm outline-none placeholder:tx-muted"
          />
          <button
            type="button"
            onClick={paste}
            className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs tx-muted hover:tx"
          >
            <ClipboardPaste size={15} /> Paste
          </button>
        </div>
        <button
          type="submit"
          disabled={state.kind === "loading"}
          className="btn-brand mt-2 flex w-full items-center justify-center gap-2 rounded-xl px-6 py-3 font-semibold disabled:opacity-70 md:mt-0 md:w-auto"
        >
          {state.kind === "loading" ? <Loader2 size={18} className="animate-spin" /> : <Download size={18} />}
          Download
        </button>
      </form>
      <p className="mt-3 px-2 text-xs tx-muted">
        Works with tiktok.com, vm.tiktok.com, instagram.com, youtu.be / youtube.com and short links.
      </p>

      {/* States */}
      <div className="mt-6">
        {state.kind === "loading" && <Skeleton slow={state.slow} />}
        {state.kind === "error" && (
          <div className="glass rounded-2xl border-l-2 border-[var(--danger)] p-5 text-sm tx">
            {state.message}
          </div>
        )}
        {state.kind === "done" && (
          <>
            <ResultCard key={url.trim()} data={state.data} sourceUrl={url.trim()} onReset={reset} />
            <AdSlot slot="result" className="mt-5" />
          </>
        )}
      </div>
    </div>
  );
}

function Skeleton({ slow }: { slow: boolean }) {
  return (
    <div className="glass rounded-2xl p-5">
      <p className="mb-4 text-sm tx-muted">
        {slow
          ? "Waking up the server, this takes a few seconds on the first request."
          : "Reading the video..."}
      </p>
      <div className="flex gap-4">
        <div className="h-28 w-20 shrink-0 animate-pulse rounded-xl bg-[var(--glass-border)]" />
        <div className="flex-1 space-y-3 py-1">
          <div className="h-4 w-3/4 animate-pulse rounded bg-[var(--glass-border)]" />
          <div className="h-3 w-1/3 animate-pulse rounded bg-[var(--glass-border)]" />
          <div className="mt-4 h-9 w-32 animate-pulse rounded-lg bg-[var(--glass-border)]" />
        </div>
      </div>
    </div>
  );
}

function ResultCard({ data, sourceUrl, onReset }: { data: Result; sourceUrl: string; onReset: () => void }) {
  const [selectedGalleryIndex, setSelectedGalleryIndex] = useState(0);
  // Indices ticked for a bulk download. Tapping a chip toggles membership here
  // AND moves the single-item preview to it, so one tap does both.
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [downloading, setDownloading] = useState(false);
  const gallery = data.gallery ?? [];
  const hasGallery = gallery.length > 1;
  const galleryTypes = data.gallery_types ?? [];
  const photoUrls = data.photo_urls ?? [];

  // A single-image Instagram post has exactly one photo and no video: render it
  // as a photo (no stray Audio button), not as a video.
  const itemType = photoUrls.length === 1 && !data.video_url
    ? "photo"
    : hasGallery
      ? (galleryTypes[selectedGalleryIndex] || "video")
      : "video";

  const key = process.env.NEXT_PUBLIC_API_KEY || "";
  const dl = (kind: "video" | "audio", idx?: number) => {
    const galleryIndex = typeof idx === "number" ? idx : selectedGalleryIndex;
    return `${API_URL}/api/download?url=${encodeURIComponent(sourceUrl)}&kind=${kind}${key ? `&key=${encodeURIComponent(key)}` : ""}${hasGallery ? `&gallery_index=${galleryIndex}` : ""}`;
  };

  // Extension taken from the bytes we actually received, so a photo can never
  // be saved as a video (and never as an extensionless "file").
  const extFor = (blob: Blob, idx: number) => {
    const t = (blob.type || "").toLowerCase();
    if (t.includes("jpeg") || t.includes("jpg")) return "jpg";
    if (t.includes("png")) return "png";
    if (t.includes("webp")) return "webp";
    if (t.includes("gif")) return "gif";
    if (t.includes("mp4")) return "mp4";
    if (t.includes("webm")) return "webm";
    if (t.includes("mpeg") || t.includes("mp3")) return "mp3";
    return (galleryTypes[idx] || "video") === "photo" ? "jpg" : "mp4";
  };

  // Used only when the backend's Content-Disposition is unavailable. Mirrors
  // build_download_filename() in backend/main.py so the fallback is the same
  // name the normal path uses: "<uploader> - <title> - Tickless.<ext>", with
  // hashtag/forbidden-character stripping, the 40-char cap, the _N gallery
  // index and the platform-specific empty-title fallback.
  const fallbackName = (idx: number, blob: Blob) => {
    const ext = extFor(blob, idx);
    const cleanPart = (raw: string) =>
      raw
        .replace(/[\u0000-\u001f<>:"/\\|?*]/g, "")
        .replace(/\s+/g, " ")
        .trim()
        .replace(/^[ ._-]+|[ ._-]+$/g, "");
    // The backend strips hashtags from the caption only, not the uploader.
    const title = (data.title || "").replace(/#\S+/g, "");
    const parts = [cleanPart(data.author || ""), cleanPart(title)].filter(Boolean);
    let stem = parts.join(" - ").slice(0, 40).replace(/[ ._-]+$/, "");
    if (!stem) {
      const platform =
        data.platform === "instagram"
          ? "instagram"
          : data.platform === "youtube"
            ? "youtube"
            : "tiktok";
      // Same condition as the backend: only an .mp4 extension is "video".
      stem = `${platform} ${ext === "mp4" ? "video" : "audio"}`;
    }
    stem = `${stem}_${idx + 1} - Tickless`;
    return `${stem}.${ext}`;
  };

  const toggleSelect = (idx: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
    setSelectedGalleryIndex(idx);
  };

  // One loop backs both bulk actions. The 300ms stagger inside is deliberate:
  // browsers silently drop a burst of simultaneous downloads.
  const downloadIndices = async (indices: number[]) => {
    setDownloading(true);
    for (const idx of indices) {
      try {
        const res = await fetch(dl("video", idx));
        if (!res.ok) continue;
        const blob = await res.blob();
        // Prefer the backend-suggested filename (Content-Disposition) so
        // naming stays consistent and identical to the single-item button:
        // capped caption, "_N" suffix, " - Tickless", real extension.
        let filename = "";
        const cd = res.headers.get("Content-Disposition");
        if (cd) {
          const m =
            cd.match(/filename\*=UTF-8''([^;]+)/) ||
            cd.match(/filename="?([^";]+)"?/);
          if (m && m[1]) {
            try {
              filename = decodeURIComponent(m[1]);
            } catch {
              filename = m[1];
            }
          }
        }
        if (!filename) filename = fallbackName(idx, blob);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      } catch {}
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
    setDownloading(false);
  };

  // `selected` is keyed by index; if the same URL re-extracts with a shorter
  // gallery, drop any now out-of-range indices rather than requesting them.
  const selection = [...selected]
    .filter((idx) => idx >= 0 && idx < gallery.length)
    .sort((a, b) => a - b);
  const allSelected = hasGallery && selection.length === gallery.length;

  // "Select all" is the bulk path now -- it stages the whole carousel and the
  // primary Download button fires it, so there is no separate Download-all
  // button to maintain alongside it.
  const selectAll = () => setSelected(new Set(gallery.map((_, idx) => idx)));
  const clearSelection = () => setSelected(new Set());
  const downloadSelected = () => downloadIndices(selection);

  // The primary Download button always acts on the selection when there is
  // one, and on the previewed item otherwise -- so selecting never adds a
  // third button, it only changes what this one does and how it reads.
  const primaryUrl =
    selection.length === 1 ? dl("video", selection[0]) : dl("video");
  const primaryLabel =
    selection.length >= 2 ? `Download (${selection.length})` : "Download";

  const primaryButton =
    selection.length >= 2 ? (
      <button
        type="button"
        onClick={downloadSelected}
        disabled={downloading}
        className="btn-brand flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
      >
        <Download size={16} />
        {primaryLabel}
      </button>
    ) : (
      <a
        href={primaryUrl}
        className="btn-brand flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold"
      >
        <Download size={16} /> {primaryLabel}
      </a>
    );

  const selectAllButton = (
    <button
      type="button"
      onClick={selectAll}
      disabled={downloading || allSelected}
      className="glass flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
    >
      <ListChecks size={16} />
      Select all
    </button>
  );

  // Deliberately not a third big button: a text-weight control with a hover
  // tint, matching the subtle-destructive pattern used in the admin panel.
  const clearButton = (
    <button
      type="button"
      onClick={clearSelection}
      disabled={downloading || selection.length === 0}
      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs tx-muted transition-colors hover:text-[var(--danger)] disabled:opacity-40"
      aria-label="Clear selection"
    >
      <X size={13} />
      Clear
    </button>
  );

  const audioButton =
    itemType === "video" ? (
      <a
        href={dl("audio")}
        className="glass flex shrink-0 items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold"
      >
        <Music size={16} /> Audio (MP3)
      </a>
    ) : null;

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="glass rounded-2xl p-5"
    >
      <div className="flex flex-col gap-4 md:flex-row md:gap-4">
        {data.thumbnail && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={data.thumbnail}
            alt={data.title}
            className="h-36 w-24 shrink-0 rounded-xl object-cover"
          />
        )}
        <div className="min-w-0 flex-1">
          <p className="line-clamp-2 text-sm font-medium">{data.title}</p>
          <p className="mt-1 text-xs tx-muted">
            {data.platform === "instagram" ? "Instagram" : data.platform === "youtube" ? "YouTube" : "TikTok"} · @{data.author}
            {data.duration ? ` · ${data.duration}s` : ""}
            {data.height ? ` · ${data.height}p` : ""}
          </p>

          {hasGallery && (
            <div className="mt-3 flex flex-wrap gap-2">
              {gallery.map((item, idx) => (
                <button
                  key={item}
                  type="button"
                  aria-pressed={selected.has(idx)}
                  onClick={() => toggleSelect(idx)}
                  className={`shrink-0 rounded-lg border-2 px-3 py-1 text-xs font-medium transition-colors ${
                    selected.has(idx)
                      ? "border-[var(--brand-primary)] bg-[var(--brand-primary)]/10 tx"
                      : "border-transparent bg-[var(--glass-border)] tx-muted"
                  }${idx === selectedGalleryIndex ? " ring-1 ring-[var(--brand-primary)]/60" : ""}`}
                >
                  {(galleryTypes[idx] || "video") === "photo" ? `Photo ${idx + 1}` : `Video ${idx + 1}`}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Gallery: the two primary controls live in a fixed two-column grid so
          they stay side by side even at 320px. Competing as flex siblings is
          what pushed them into a distorted vertical stack as soon as the label
          grew to "Download (N)". Audio comes next as a normal-sized action,
          and Clear trails the row: it is text-weight, so it never reads as a
          third big button -- the flex-wrap only drops it onto its own line when
          there is genuinely no room for it. */}
      {hasGallery ? (
        <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2">
          <div className="grid min-w-[280px] flex-1 grid-cols-2 gap-3">
            {primaryButton}
            {selectAllButton}
          </div>
          {audioButton}
          {clearButton}
          {downloading && (
            <span className="text-xs tx-muted">Preparing your files…</span>
          )}
        </div>
      ) : (
        <div className="mt-5 flex flex-wrap items-center gap-3">
          {primaryButton}
          {audioButton}
        </div>
      )}
    </motion.div>
  );
}
