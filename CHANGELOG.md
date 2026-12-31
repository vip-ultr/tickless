# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Entries use these categories: **Added** for new features, **Changed** for changes
in existing behaviour, **Deprecated** for features being phased out, **Removed**
for features taken out, **Fixed** for bug fixes, and **Security** for
vulnerability fixes. The newest release comes first and dates are ISO 8601.

Versions were cut retroactively from the commit history — each heading links to
the commit range it shipped — and work that has landed but has not been cut yet
lives under [Unreleased].

## [Unreleased]

### Added

- **Clean (`/clean`).** Strip AI provenance metadata from a file you upload:
  C2PA / JUMBF Content Credentials, the IPTC *made with AI* source type, AI
  prompt and tool-name fields, PNG generation recipes, and recorded edit
  history. Standalone page in the same shape as `/clip`, reachable from a new
  **Clean** nav link. One request handles everything: the upload is read,
  cleaned into a temp dir, streamed back with the counts in `X-Clean-Removed`,
  `X-Clean-Had-AI` and `X-Clean-Signals`, and deleted, so unlike `/clip` there
  is no parked source and no token round-trip. Supports MP4, MOV, M4V, JPEG,
  PNG, WebP, HEIC, HEIF, AVIF, MP3 and M4A under a 200 MB cap.
  The engine is ExifTool (`libimage-exiftool-perl`, added to the Dockerfile)
  because it is the one tool that reads the JUMBF container across every one of
  those formats from a single command line; MP3 takes a separate FFmpeg path
  since ExifTool refuses to write MP3 at all. Three traps, found by testing the
  real binary rather than trusting documentation, shaped `backend/cleaner.py`:
  ExifTool **silently downgrades an unknown flag to a warning and still exits
  0** when another flag in the same call is valid, so the widely published
  AI-strip command (including ExifReader's) contains a dozen flags that do not
  exist and does far less than it appears to; a zero exit code is **not** proof
  of removal, because GIF returns 0 while removing nothing, so the output is
  re-read and the JUMBF block asserted gone; and C2PA in MP3 lives in an ID3
  `GEOB` frame that ExifTool cannot even see. Scope is **AI-only mode only**,
  with no full-wipe switch: camera EXIF, GPS, copyright and the ICC profile
  survive, and a test asserts that. The page carries a permanent *What it does
  not remove* panel, because SynthID and marks like it live in the pixels where
  no metadata tool reaches, and the framing is file hygiene rather than
  defeating detection.

- **Caption (`/caption`).** English captions from an uploaded video (upload-only;
  no link mode yet). The backend parks the file in temp, extracts mono 16 kHz
  audio, and transcribes it with Groq `whisper-large-v3-turbo`; if the transcript
  is too thin (under 5 words / 3 s / 8% of the runtime), the job stops at
  `needs_frames` and offers 6 timestamped thumbnails; the user picks 1–3 and
  Groq `qwen/qwen3.8-27b` describes them, then `openai/gpt-oss-20b` writes the
  caption in the chosen length/tone with an optional hashtag count (3/5/8/10/15).
  Jobs are in-memory with a 1 h TTL, sources are deleted on completion, and a
  backend restart loses jobs by design. Rejects >250 MB / >30 min / non-video
  inputs, validates frame indices/counts, and refuses a transcript-only run when
  the transcript is too thin. The frontend adds `/caption`, length/tone/hashtag
  options, a frame picker, copy/download `.txt`, and the nav/sitemap/legal copy.
  Verified live with Groq: a clear-speech clip produced a transcript and a
  5-hashtag caption; a music-only clip correctly required frames and produced a
  visual caption from 2 selected frames. Added `backend/tests/test_caption.py`
  (9 tests); the local clip trim tests skip when the dev ffmpeg lacks libx264
  (the Docker image includes it). The Groq key stays server-side
  (`backend/.env` / Render env); no key is in the frontend bundle.
- **Multi-select carousel downloads.** Gallery chips are toggleable — one tap
  ticks the item *and* moves the single-item preview to it, so the single-item
  **Download** keeps behaving exactly as it did. Ticking two or more relabels
  that button to **Download (N)** and points it at the staged items through the
  same staggered loop; with none or one ticked it stays a native `<a href>`,
  which deliberately keeps it off the CORS path the filename fix below depends
  on. Chips carry `aria-pressed` for assistive tech, selected indices are
  clamped to the current gallery length, and both bulk actions disable under a
  shared "Preparing your files…" status while a run is in flight.
- **Select all** is a primary action of its own: a `ListChecks`-icon button
  that stages the whole carousel in one tap, ready for **Download (N)**. This
  is what takes over from Download all below.
- **Cancel ads for the current page load.** Every house ad now carries a small
  **Cancel** control beside its **Visit** badge. Pressing it hides the ad slots
  for the rest of the page view and records the cancellation against a token
  the frontend mints in memory. Nothing is written to storage, so a reload mints
  a fresh token the backend has never seen and the ad comes back immediately —
  the opt-out lasts exactly one page load and is never permanent, while
  client-side navigation keeps it alive for the rest of the visit. Nothing is
  keyed on IP or login, either of which would leak it into a later load.
  Server-side, `POST /api/ads/dismiss` records the cancellation and
  `GET /api/ads?session=…` honours it, so a slot that mounts after the press is
  filtered too even if the local flag were lost; its TTL only bounds how long an
  orphaned record lingers — it is not what brings the ad back, the fresh token
  is. The store is process-local and hard-capped rather than Supabase-backed:
  it is per-page-view state, it should evaporate on restart, and it must not
  accumulate rows for an unauthenticated endpoint. The **Visit** label keeps its
  old behaviour — it sits in a `pointer-events-none` wrapper so clicks still
  fall through to the ad link, and only **Cancel** opts back in.
- **Structured data (JSON-LD).** `FAQPage` on `/faq`, plus `HowTo` and
  `WebApplication` on `/`. All three are generated from the same `FAQS` and
  `STEPS` constants the visible copy renders from, so the schema and the page
  cannot drift apart, and `<` is escaped on the way out so a value can never
  close its own `<script>` tag. Deliberately no `AggregateRating`: there are no
  real ratings to report, and asserting them would be a manual action under
  Google's search spam policies. Before this the site had no structured data at
  all, so none of its FAQ or how-to content was eligible for rich results or
  for the answer engines.
- **`llms.txt`, served at `/llms.txt`.** A short plain-text summary of what
  Tickless is plus a link to every page, written for the crawlers that fetch it
  before they fetch HTML. Speculative upside only, but it costs one static file.
- **A daily extraction health check** (`.github/workflows/health-extract.yml`)
  that calls `/api/health/extract` once a day at 08:07 UTC. That endpoint runs a
  real extraction against a known-good TikTok link and returns 503 with an error
  code when the extractor is broken. Until now the keep-warm workflow was the
  only automated probe and it deliberately never touched yt-dlp, so a TikTok
  signature change could break every download while every liveness check stayed
  green. It is scheduled inside the 08:00-21:59 UTC keep-warm window so it
  reuses a boot that is happening anyway and adds no Render instance-hours.
- **Backend error tracking with Sentry** (`sentry-sdk[fastapi]`). Initialised
  only when `SENTRY_DSN` is set, with `send_default_pii` off so events carry
  nothing that would contradict the privacy promise. Without a DSN the SDK is
  never even imported, so local and CI runs are exactly what they were before.
  Paste a DSN into the Render dashboard to turn it on. Frontend tracking is not
  part of this change. `/api/health/config` gained a `sentry_configured`
  boolean so a deployed container can be checked from the outside: it reports
  whether the SDK actually initialised at boot and never echoes the key, which
  is that endpoint's existing promise — report the wiring, leak no value.
  `backend/.env.example` documents `SENTRY_DSN` and `SENTRY_ENV`, and
  `frontend/.env.example` reserves `NEXT_PUBLIC_SENTRY_DSN` for the day
  `@sentry/nextjs` lands; nothing reads that one yet.
- **A slide picker on the Clip page.** A multi-slide post now opens on its
  first *video* instead of its first slide, with a chip per video so the user
  can move between them and queue clips from several in one session. Photos are
  never offered — there is no stream to trim and a mixed Instagram carousel is
  usually mostly photos — so they are summarised in one caption ("N videos · M
  photos skipped") rather than listed as though they were choices. Each chip
  carries the slide's own index into the gallery, which is what the backend
  resolves with, while the label counts *videos* so the first chip reads
  "Video 1" even when it sits at slide 3. Only the selected video is fetched,
  on selection rather than up front, so a ten-item post costs one download
  instead of ten; switching stops the outgoing playback, revokes the old object
  URL and resets the trim handles, because carrying an end point past the new
  video's duration would quietly cut nothing. A post with no video at all gets
  its own non-error state saying so, with a link to the download page, rather
  than the red danger panel — nothing about a photo-only carousel is broken.
  Single videos and uploads render exactly as they did before.
- **An advertiser-facing page at `/advertise`.** The house-ad system already
  held everything a buyer asks for — three slots, pixel targets, the format
  and size limits, impression and click counters — but none of it was
  reachable from outside `/admin`, so a brand wanting to buy a placement had
  nowhere to land and only the legal inbox to write to. The page carries what
  an enquiry actually needs: each placement drawn at its own aspect ratio
  (leaderboard 728x180 / 480x90, in-content 728x180 / 480x140, result
  728x250 / 480x220, matching `SLOT_SIZE_HINTS` in the admin and `SLOT_SIZES`
  in `AdSlot.tsx`), the creative spec lifted out of `ads.py` (PNG/JPEG/WebP/
  GIF, 2 MB, static images only, no HTML/JS/video/iframe, cover-cropped so
  art has to be built to the box), the placement rules from the product plan
  (max three units per page, fixed reserved height, labelled and dismissible
  per visit, no pop-ups or autoplaying audio, never over the input or the
  download button, no third-party tracking cookies), a Good-fit / Not-a-fit
  pair of cards that filters the obvious bad buys, and a four-step process
  ending in flight reporting drawn from counters that already exist.
  Rates are deliberately **not** published: the page says so and explains
  that price depends on unit, flight length and what else is booked, so
  quoting per flight beats publishing a number that is wrong for most
  readers. Contact is a `mailto:` to a new, dedicated `ADS_EMAIL` with the
  subject and a five-line body prompt prefilled, and the address is also
  printed as text — deliberately a different inbox from `CONTACT_EMAIL`, so a
  paid enquiry never lands in the takedown queue. Linked from the footer's
  Company column and added to the sitemap at 0.5, and **not** from the nav
  bar, which carries conversion links only.
- **YouTube downloads, no cookies.** YouTube links (watch, youtu.be and
  Shorts) now work end to end. yt-dlp's default player clients plus the
  self-hosted bgutil PO-token provider solve YouTube's bot wall without
  account cookies, and a local Node runtime supplies the JS challenge solver.
  The extractor no longer pins the old `web_safari` client (which forced
  SABR/403); it uses the current DASH streams and merges video+audio with
  ffmpeg into an H.264/AAC MP4. Verified with a real 1080p download of
  `youtu.be/QTXLnc3wk4Q` (79 s, 20.4 MB) through `/api/download`. This also
  fixed a latent bug where a successful yt-dlp download returned no path.

### Changed

- **The `docs/` set was brought current with the code** for the first time
  since most of it was written in July. Every document now carries a
  *Written* / *Last updated* header and an honest status, and
  `docs/README.md` is a real index with the maintenance rules (bump the date,
  never delete a decision silently, feature plans become records once they
  ship).
  `product-plan.md` no longer claims "No code written yet": the extraction
  section describes the Cobalt -> yt-dlp -> embed-markup cascade instead of the
  never-built `aweme` fallback, the architecture diagram gained the sidecar and
  Supabase, feature scope lists what ships and what is still open from v2, and
  every build phase has a status. Its monitoring section was corrected: the
  keep-warm workflow pings health endpoints and **no** scheduled job tests
  extraction, and Sentry was never wired up.
  Its brand-colour block is marked as superseded by locked decision 23, since
  the shipped palette is green primary with no gradients and the two
  contradicted each other.
  `clip-feature-plan.md` and `instagram-plan.md` are marked shipped with the
  releases that carried them, and flag the three places the code moved on
  (carousels, the removed `/instagram` route, YouTube).
  `content.md` was reconciled against the frontend for the first time since it
  was written: Instagram, Clip, PWA, consent and ad strings added; the quality
  selector, "Download another" and the slideshow teaser removed as never
  shipped; error copy matched to `ERROR_MESSAGES`; section 10 logs all of it.
  `growth-strategy.md` gained a "where this stands" block tracking which SEO
  items are done and which are left, `legal-posture.md` was reviewed and its
  health-check claim corrected, and both were revised again once the gaps the
  block identified (JSON-LD, `llms.txt`, the `/clip` and `/dmca` sitemap
  entries) were closed the same day.
- **Clear** is now a text-weight control with a `--danger` hover tint rather
  than a third full-size button, matching the subtle-destructive pattern
  already used in the admin panel. The action row reads as two primary buttons
  plus one quiet affordance.
- **Audio (MP3) now sits before Clear** in the gallery action row. The audio
  control is a real, full-sized action, so it belongs alongside Download and
  Select all; Clear is the quiet destructive affordance and now trails the row
  rather than splitting the two groups apart.
- **The cookie consent card went from three affordances to two.** The first
  layer is now **Accept all** and **Reject all** as equal-weight buttons —
  same height, width and weight, only the fill differs, which is the shape
  CNIL fined Google, Meta, Microsoft and TikTok for not having — plus a
  top-right **✕**, with "Manage choices" moved out of the button stack and
  into the copy block where it belongs to the sentence it explains instead of
  floating as a centred third pseudo-button. The ✕ is wired by the library to
  `hide()` + `acceptCategory([])`, so dismissing the card is a rejection and
  no optional cookie is written either way. "Manage choices" is a real
  `<button data-cc="show-preferencesModal">` inside the description rather
  than the library's `showPreferencesBtn` — that is what lets it sit in the
  text at all, and the library re-binds `data-cc` against `.cm__body` when the
  modal HTML is generated, so it stays live (clicked through, not assumed).
  The card's surface also stopped being the light frosted tint, which at 88%
  opacity let bright page content bleed through as grey haze, and now uses the
  same near-opaque `.glass-strong` midnight slate as the nav, with a
  `@supports` fallback for browsers without `backdrop-filter`. On mobile the
  action row tightened from 44px to 40px buttons with reduced paddings,
  taking the sheet to about 174px — roughly a fifth of a phone screen.
- **The install prompt dropped its second button.** It rendered **Install**
  next to a **Not now** control (labelled **Got it** on iOS), duplicating the
  top-right ✕ the card already carries. One action now: **Install** where a
  programmatic prompt exists, and on iOS — where no programmatic prompt does —
  the card is informational and relies on the same ✕. The button row no
  longer renders when there is no button in it, so the empty gap it would
  have left is gone with it.
- **Site traffic now counts page views instead of browser sessions.** The
  visit beacon fired once per `sessionStorage` session and only on the first
  load, so the admin's hit total behaved like sessions and ignored in-app
  navigation. It now fires on every document load and every route change, and
  the admin shows page views next to unique visitors in every time card and in
  a daily chart with a Page views / Unique visitors toggle. The existing
  `total_visits` hit count is now the page-view count; the backend comment and
  the privacy page say so. Unique visitors still use the daily salt, so
  multi-day totals count a returning visitor again on a new day, which is
  noted on the page.

### Fixed

- **Some Instagram reels downloaded as a `.jpg` instead of an `.mp4`.** A
  copyright-flagged reel (Instagram's embed payload reports
  `context.copyright_blocked: true`) comes back as a `GraphVideo` with
  `is_video: true` but **no `video_url` field at all** — the file itself is
  withheld from the logged-out embed, leaving only `display_url`, the poster
  frame. `extractOldPost()` checked for `video_url`, found none, and fell
  straight through to the `display_url` branch, returning `isPhoto: true`; it
  never consulted `is_video`, which was present the whole time. So a 46-second
  clip arrived as `instagram_<id>.jpg`. Two defects compounded: `getPost()`
  judged each extraction stage by whether it returned *JSON* rather than
  whether it returned a *file*, so as soon as the embed page answered the
  cascade froze and the later GraphQL stage — which for that same post still
  carries the file — never ran. Every stage is now judged by `hasMedia()` and
  falls through when it yields structure but no file, a throwing stage skips
  to the next instead of aborting the cascade, and a video-shaped node that
  shipped no video URL is refused by all four extraction paths (`extractOldPost`,
  `extractNewPost`, and both carousel branches) rather than demoted to a photo.
  The honest failure when every stage withholds the file is now `fetch.empty`,
  not a poster frame. Covered by `test_ig_copyright_blocked_reel_is_not_served_as_a_photo`,
  A/B verified to fail without the fix (it reproduced
  `instagram_DeuQdvFsdC9.jpg` on the original code).
- **"Download all" produced wrong filenames and file types.** Files arrived as
  `tickless_<entire caption>_1` with no extension, so Windows showed an unknown
  "file" and photos and videos were indistinguishable — while a single-item
  download of the same post produced the correct
  `user - caption_1 - Tickless.jpg`. One cause covered both symptoms:
  `CORSMiddleware` set `allow_headers` (the *request* direction) but never
  `expose_headers`, so a cross-origin `fetch()` was not permitted to read
  `Content-Disposition` and the frontend silently fell back to an uncapped,
  extensionless name. A plain `<a href>` navigation is not subject to CORS,
  which is exactly why the two paths disagreed — the backend was already
  computing the right name. The API now exposes `Content-Disposition`, and the
  frontend fallback mirrors `build_download_filename()` (hashtag and
  filesystem-character stripping, the 40-char caption cap, the `_N` index
  suffix) and derives the extension from the bytes actually received, so a
  photo can never be saved as a video even if the header goes missing again.
  Covered by `test_cors_exposes_content_disposition`, A/B verified to fail
  without the fix.
- **On mobile the action row collapsed into a distorted vertical stack** as
  soon as the label grew to "Download (N)" — two controls that should sit side
  by side pushed each other onto their own lines and came out misshapen. The
  two primary controls now live in a fixed two-column grid, which cannot stack
  at any viewport width, with Clear flex-wrapping onto its own line only when
  there is genuinely no room left for it.
- **The FAQ told users to press a button that no longer exists.** Two answers
  said "use Download all" and "hit Download all", but that control was replaced
  by **Select all** plus **Download (N)** when multi-select landed. Both now
  name the buttons that are actually on screen.
- **The homepage promised a quality selector that was never built.** The hero
  subhead said "pick your quality" and How-it-works step 3 said "Pick HD,
  standard, or audio", while the result card offers exactly one video file plus
  audio. Both strings now describe what happens. A real quality picker is still
  an open v2 feature rather than something the copy advertises.
- **`/clip` and `/dmca` were missing from the sitemap**, so neither page was
  ever offered to crawlers. The sitemap now lists all eight public routes with
  per-page priorities and still omits `/admin`.
- **`robots.txt` named no AI crawler.** It was a single blanket `*` entry, which
  left the answer-engine bots to an implicit default and would have been
  silently overridden by any later blanket rule. They now get an explicit
  allow-list ahead of the catch-all.
- **`frontend/.env.example` was never actually in the repository.** The 0.3.0
  release notes list it as shipped, but `frontend/.gitignore`'s blanket `.env*`
  overrode the root `!.env.example` negation, so the file existed only on the
  machine that created it and a fresh clone had no frontend template at all.
  The negation now lives in `frontend/.gitignore`, where it can actually reach,
  and the file is committed for the first time.
- **The Clip page fed a JPEG to its own player.** `/api/download` was called
  with no `gallery_index`, so it fell back to slide 1 — and on a mixed
  carousel slide 1 is very often a photo. The preview then handed
  `image/jpeg` bytes to `<video>`, which is why a post that previewed perfectly
  on the download page came up broken here. The player now asks for the video
  it actually wants. The endpoint already supported the index, so nothing on
  that side changed; the request was simply never made.
- **Instagram links could never be clipped at all.** `/api/clip` resolved its
  source with yt-dlp alone and had no `gallery_index` parameter, while
  `/api/extract` and `/api/download` both route Instagram through Cobalt —
  yt-dlp is rate-limited for Instagram from this IP. Every Instagram clip
  request therefore answered 502, even while the preview beside it loaded
  fine. Both paths now go through one shared resolver, so the slide shown in
  the preview is by construction the slide that gets trimmed, and the endpoint
  gained `gallery_index` (clamped, so a stray index cannot 500) plus the `_N`
  filename suffix `/api/download` already applied, so two clips taken from
  different slides cannot save over each other. A resolved photo is refused
  with the same 400 a TikTok photo post already returns, instead of letting
  ffmpeg fail into an opaque 502. TikTok and YouTube keep the yt-dlp path that
  already worked, which `test_clip_tiktok_still_uses_ytdlp` now pins.
- **Ads were slow to appear, and an ad request could stall the entire
  backend.** Four separate costs stacked up. A page renders two or three slots
  and each made its own `/api/ads` round trip. None of them could start until
  React had hydrated. Nothing warmed the API origin, so the first call paid DNS
  + TCP + TLS behind everything else. Worst, the backend's Supabase read ran
  *on the event loop*: `supabase-py` returns a synchronous `httpx` client, so an
  `async def` handler calling `.execute()` blocked every other request for as
  long as the read took — which is the "sometimes", because an ad fetch landing
  during an extraction made both of them wait. The frontend now issues **one**
  request per page (the endpoint has always accepted no `slot`, so the split
  happens client-side), starts it when the chunk evaluates rather than after
  hydration, and the root layout pre-connects to the API origin so connection
  setup overlaps the HTML and JS download. The backend holds the active
  catalogue in a 60-second memory cache — dropped by every admin mutation, so
  publishing still takes effect immediately — and runs its read in a thread
  pool: measured, a 4.9s cache miss no longer delays `/api/health`, which
  answered in 13ms alongside it, where it previously would have queued behind
  it. Cache hits are 0.0ms server-side. `Server-Timing: ads;dur=…` now reports
  the read's cost (and is CORS-exposed), so the next "why are ads slow" is
  answerable from DevTools instead of by re-measuring from a laptop. The two
  halves deploy independently — the no-`slot` form of the endpoint predates
  this change. `product-plan.md`'s ad-delivery paragraph now describes the
  same flow.
- **Booked ad campaigns could never expire.** `starts_at` and `ends_at` have
  been in the schema and accepted by `POST /api/admin/ads` since the ad system
  shipped, but `_read_active_ads()` filtered on `is_active` alone — so a
  two-week flight would have kept serving indefinitely, which is a refund
  waiting to happen, and the admin offered no date fields to set in any case.
  The window is now applied on the path that serves ads, deliberately in
  Python after the one cached read rather than in SQL, so the single round
  trip covering every slot on the page survives and the rule stays testable
  without a live PostgREST. Two decisions worth knowing: a bare
  `YYYY-MM-DD` end date runs through the **whole** of that day (UTC), so a
  campaign sold as "1-7 Oct" means what both sides think it means instead of
  switching off at midnight before the 7th began; and an unparseable
  timestamp is treated as open-ended rather than as "hide it", because a bad
  value should show an ad a little long rather than silently drop a paid one.
  Rows with no bounds are untouched, so house ads — which leave both fields
  empty — can never be filtered out, and the 60-second cache TTL bounds any
  overrun past `ends_at`. The admin gained the two date fields with their
  semantics spelled out underneath, shows the flight window in the list, and
  `create_ad` now rejects `ends_at` before `starts_at`. Two tests cover the
  window against an explicit clock, so they cannot rot as the dates pass.
- **The site claimed it had no ads while rendering them.** The homepage
  feature card said "Ads keep the lights on later" and the FAQ said "If ads
  appear later they are only there to cover server costs" — on pages that were
  already serving three ad slots. Both now describe ads as the thing paying
  the bills. The FAQ also gained a "Can I advertise on Tickless?" entry
  pointing at the new page, which is the only cross-link between the
  visitor-facing and advertiser-facing halves of the site.

### Removed

- **Download all.** Select all stages the carousel and **Download (N)** fires
  it, so the same capability is reachable without a third competing button.
- The `mobile/` React Native app, which was never part of a release. Its source
  stays recoverable from git history, and the `docs/mobile-app-{research,plan,
  handoff}.md` planning notes went with it so contributors aren't pointed at an
  app the repo doesn't contain.

## [1.0.0] - 2026-09-26

First stable cut: the point at which the deployed product and the repository
agree.

### Added

- **Instagram single-image posts download again.** Static (`GraphImage`) posts
  were the one Instagram shape that still failed, with `error.api.fetch.empty`.
  Instagram answers the embed page with `contextJSON: null` for them, so every
  structured stage of the extraction cascade (mobile API → embed JSON → web
  GraphQL) came back empty — even though the file was sitting in that same page
  as `<img class="EmbeddedMediaImage">`. `parseEmbedMarkup()`
  (`backend/cobalt/api/src/processing/services/instagram.js`) is a strictly
  last-resort stage that scrapes that markup and rebuilds the `shortcode_media`
  node `extractOldPost()` already consumes, so filenames, `isPhoto → redirect`
  and the caption / author / cover forwarding are all untouched. It only runs
  once every structured stage has failed and refuses anything that is not a
  static `GraphImage`, so carousels (which get a populated `contextJSON`) and
  reels (which render no `EmbeddedMediaImage` at all) always keep their existing
  paths.
- Offline regression test `test_ig_single_image_embed_markup_fallback`, driven
  from `backend/test_backend.py` against real saved embed pages in
  `backend/fixtures/`. It asserts the recovered URL, username, caption and media
  id, and that sidecar, video and reel-style pages are refused. The suite moved
  from `45 passed, 1 failed` to `47 passed, 4 skipped`.
- PNG icons in the web manifest so installing the PWA shows the real artwork
  instead of a generic glyph.
- Vercel Web Analytics (`@vercel/analytics`), cookieless and aggregated.

### Changed

- `requestHTML()` returns `false` when the embed page's `init` payload is
  missing or malformed, instead of throwing out of `getPost()`'s single `try`
  block where it silently skipped the GraphQL stage.
- README attribution now links to `optivislabs.com`; unused Next.js boilerplate
  SVGs removed from `public/`.

## [0.6.0] - 2026-08-28

Instagram reliability pass, plus Clip editor interaction fixes.

### Added

- An outbound proxy scoped to the Cobalt sidecar to get past Instagram's
  per-IP rate limits, with an end-to-end proxy self-test that fails loudly if
  the proxy cannot reach Instagram.
- Instagram caption, author and public cover URL now flow through
  `match-action` into the Cobalt response, so photo posts preview with the same
  metadata TikTok posts already had.
- Clip: **Play** toggles to **Pause**, and playback auto-pauses when a trim
  handle is dragged.

### Fixed

- Single-image Instagram posts only resolved through the loopback tunnel; the
  photo now uses the public CDN redirect.
- TikTok image previews, unique filenames for multi-image posts, and captions
  being truncated too aggressively.
- Clip: Play/Pause now truly pauses and resumes, and the player only resets
  when the selected range changes — not on every handle move.
- Clip editor video height capped so it stays responsive on desktop.

## [0.5.0] - 2026-08-13

Clip ships.

### Added

- **Clip** (`/clip`): turn one source video into many manual segments, plus
  audio-only extraction. `POST /api/clip/upload` parks a pasted-link or uploaded
  source (max 500 MB) and returns a token and duration; `POST` / `GET /api/clip`
  trims one `[start, end]` segment — video or audio-only — and streams it back.
  Nothing is persisted: sources are trimmed lazily on download and the temp dir
  is purged after an hour by a background sweep. The navbar links to `/clip`.
- `.env.example` documents the Clip environment variables.

### Fixed

- Clip downloads did nothing: the frontend used `fetch` → `blob` → `a.click()`,
  which silently fails because a programmatic click outside a user gesture is
  ignored. `/api/clip` also accepts `GET` (query parameters, API key via `?key=`
  like `/api/download`) and the buttons are native `<a href>` links, so the
  browser actually saves each clip. Verified end-to-end against a live server.
- The mobile slide nav had a fixed `52vh` height and no scroll, cutting off the
  new Clip link on small screens — now `max-h-[85vh]` with `overflow-y-auto`.
- pnpm 11 `allowBuilds` format restored so CI and Vercel installs pass; pnpm
  version pinned and a root `vercel.json` added for reliable deploys.
- `pnpm-workspace.yaml` repaired so the workspace install is reproducible.
- Instagram `no_media` yt-dlp fallback restored.
- Footer link columns no longer cram on narrow mobile (iPhone / Z Fold), the PC
  "Load video" button no longer wraps, and iOS Safari is responsive again.
- README, product plan and this changelog synced with the Clip feature.

## [0.4.0] - 2026-08-08

Cobalt is co-located with the backend, and Instagram survives a cold start.

### Added

- TikTok photo posts are supported by falling back to Cobalt.
- `backend/conftest.py` so the test suite is order-independent: yt-dlp's plugin
  loader can rebind `sys.modules['extractor']` mid-session, and a meta-path
  finder plus an autouse fixture keeps the local module pinned so
  `cobalt_client` imports resolve regardless of test order.

### Changed

- **Cobalt now runs as a sidecar inside the backend container** instead of a
  second Render service. Render routes service-to-service traffic internally,
  straight at the spun-down container, which refuses the connection instead of
  going through the public proxy that would boot it — so the backend could never
  wake Cobalt and Instagram only worked for about fifteen minutes after a manual
  redeploy. Co-locating them removes that failure mode entirely. Documented in
  the README architecture section.
- Backend image: Node 22 pinned from NodeSource and corepack dropped, and the
  Docker build context made self-contained under `backend/`.
- `/api/extract` runs its extraction work in the threadpool
  (`run_in_threadpool`) so a cold-start warmup of up to `COBALT_WARMUP_BUDGET`
  (~55s) cannot freeze TikTok extraction or health checks for the same user.

### Fixed

- Instagram cold-start 502: the backend no longer fire-and-forgets a single ping
  to Cobalt. `cobalt_client._warm_up_cobalt()` polls until Cobalt actually
  responds (`COBALT_WARMUP_BUDGET`, default 55s; `COBALT_WARMUP_INTERVAL`,
  default 3s), which safely covers Render free tier's measured ~23s cold boot.
  The first Instagram download after idle now waits for Cobalt to wake instead
  of failing with `extractor_down` — no more manual redeploy.
- Instagram login-wall errors (`error.api.fetch.empty`) map to the canonical
  `no_media` message with a clean 400 instead of a generic server error.
- `start.sh` forces `COBALT_URL` to loopback so a stale dashboard env var cannot
  break Instagram.

## [0.3.0] - 2026-08-01

Legal, community, CI, and the cookie-less YouTube path.

### Added

- Cookie-less YouTube bot-wall defeat via a PO-token provider built on a Rust
  crate, so no npm package or Chrome binary is needed and the Docker image still
  builds.
- Professional Terms, Privacy and Copyright pages, a DMCA takedown page, the
  founder-level legal-posture document, and a rewritten README.
- Tier A + Tier B community files: `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`,
  `SECURITY.md`, `NOTICE`, this `CHANGELOG.md`, a CI workflow, and
  `frontend/.env.example`.
- YouTube cookie diagnostics: `/api/health/extract` and `/api/health/config`
  report cookie and PO-token wiring without leaking any value, and neither ever
  returns a 500.

### Changed

- YouTube dropped from the frontend copy; the backend extraction path is
  untouched.

### Fixed

- Instagram `error.api.fetch.empty` returns a clean `no_media` (400) instead of
  a 502.
- Instagram 502 on Render cold start: warm up Cobalt and retry 5xx responses.
- YouTube geo/country locks, bot-wall prompts, and missing-Node signature
  solving each produce a specific, clean error rather than a 500.
- A unified `ExtractionError` class so Cobalt failures surface as errors the
  client can map instead of an unhandled 500.

## [0.2.0] - 2026-07-31

Instagram arrives on a self-hosted Cobalt, galleries work, and a long
deploy-hardening run lands.

### Added

- **Instagram downloads via a self-hosted Cobalt instance**, with a dedicated
  `cobalt_client` and routing tests in `backend/test_cobalt.py`. Vendored Cobalt
  lives in `backend/cobalt/` and is built into the image.
- Instagram carousel and photo-only posts through Cobalt's picker, an item-aware
  gallery UI with per-item downloads, and a Download-all button.
- YouTube download through yt-dlp on the single-page flow, plus a cookie auth
  path and a cookie-less browser fallback.
- PWA install (add-to-home-screen) with an ordering fix for the install card.
- Per-device ad creatives (desktop and mobile) with a fallback and an
  at-least-one rule.

### Changed

- Brand pass: green becomes the primary colour and blue the accent, the wordmark
  is recoloured, and the install card and glass surfaces are locked to the
  design tokens.
- Ad geometry settled — leaderboard and in-content heights, responsive sizing,
  and an in-content banner that matches the download card width.
- Cookie-consent banner and preferences modal tightened across breakpoints.

### Fixed

- Instagram downloads proxied through the backend instead of yt-dlp.
- Galleries: unique filenames, correct photo media types, and explicit per-item
  buttons (the earlier zip/iframe approach was removed as unusable).
- Vercel installs: `pnpm-workspace.yaml` force-added (it was gitignored), pnpm
  version pinned, build-script approvals granted, and a root `vercel.json`
  added.
- The Docker image can start Cobalt: git installed and a real repository
  initialised so `version-info` can parse it.
- IP-locked CDN downloads, device font fallback, admin panel mobile overflow,
  ad-slot empty space, and the health/config endpoints that could 500.

## [0.1.0] - 2026-07-28

First usable release.

### Added

- FastAPI extraction backend: `POST /api/extract` with API-key auth and rate
  limiting, `GET /api/download` to stream the clean file, and health checks
  (`/api/health`, `/api/health/extract`).
- The complete Next.js frontend: single-page download flow, glass design system,
  cookie-consent banner with a preferences modal, and footer.
- Ad system with an admin panel — slot sizes with hints, creatives, a styled
  delete modal, and per-platform download statistics.
- Privacy-first site visit tracking with an admin traffic dashboard.
- Instagram downloader with a platform registry, so new platforms can be added
  without touching the flow.
- Product plan, content document, and a growth strategy from deep research.

### Changed

- Clean, human-readable filenames on the user's device.
- `glass-strong` surfaces fixed through tint opacity rather than extra blur,
  with a couple of blur passes to match the shipped design.
- A thin brand-coloured scrollbar on desktop.

### Fixed

- IP-locked CDN downloads, device font fallback, and an over-large cookie
  banner.
- `.env` loaded before the admin and Supabase configuration is read.
- `requirements.txt` pins synced with the verified deployment environment.
- Ad "Visit" badges no longer swallow clicks intended for the ad link.
- Single-page product structure (removed `/instagram`), admin panel mobile
  overflow, and the visits card.
- `IG_SESSIONID` URL-decoded, since browsers copy it percent-encoded.

[unreleased]: https://github.com/vip-ultr/tickless/compare/566c882...HEAD
[1.0.0]: https://github.com/vip-ultr/tickless/compare/1459cdb...566c882
[0.6.0]: https://github.com/vip-ultr/tickless/compare/1bf111a...1459cdb
[0.5.0]: https://github.com/vip-ultr/tickless/compare/ec7515d...1bf111a
[0.4.0]: https://github.com/vip-ultr/tickless/compare/2abd0d1...ec7515d
[0.3.0]: https://github.com/vip-ultr/tickless/compare/b2d6aac...2abd0d1
[0.2.0]: https://github.com/vip-ultr/tickless/compare/65632d0...b2d6aac
[0.1.0]: https://github.com/vip-ultr/tickless/commits/65632d0
