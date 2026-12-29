FROM python:3.12-slim

# NOTE ON BUILD CONTEXT: this image is built from `backend/` (render.yaml sets
# dockerContext: backend and dockerfilePath: Dockerfile). Everything the build
# needs lives under backend/ — including backend/cobalt/, which is the Cobalt
# source vendored into this directory so it sits inside the build context.
# Do NOT reference `backend/...` or `cobalt/...` paths here; from the build's
# point of view the context root IS backend/.

# ffmpeg needed for audio/slideshow handling.
# libimage-exiftool-perl is the Clean tool's engine (/clean): it is the one
# tool that understands the C2PA/JUMBF container across JPEG, PNG, WebP,
# HEIC, AVIF, MP4 and MOV from one command line. See backend/cleaner.py.
# Node is REQUIRED twice over:
#   1. yt-dlp's YouTube signature/"n"-challenge solver (without it extraction
#      fails with "No video formats found" even with cookies), and
#   2. Cobalt itself, which we now run as a LOCAL SIDECAR in this same
#      container (see COBALT SIDECAR below).
#
# We install Node 22 from NodeSource rather than Debian's `nodejs` package.
# python:3.12-slim is bookworm, whose nodejs is 18.20.4: EOL, older than what
# Cobalt 11.x targets, and it does not reliably ship `corepack`, which the
# cobalt build below needs. Pinning the major here avoids a class of build
# breakage that would only show up on Render.
#
# We still deliberately do NOT install chromium. The PO-token provider is the
# Rust port (bgutil-ytdlp-pot-provider-rs), a single static binary.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg ca-certificates curl git gnupg libimage-exiftool-perl \
    && mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key \
        | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_22.x nodistro main" \
        > /etc/apt/sources.list.d/nodesource.list \
    && apt-get update && apt-get install -y --no-install-recommends nodejs \
    && node --version \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Always pull the latest yt-dlp at build time (TikTok breaks the old one).
RUN pip install --no-cache-dir --upgrade yt-dlp

# PO-token provider (cookie-less YouTube bot-wall defeat).
#   - Python plugin (bgutil-ytdlp-pot-provider==1.3.1) registers with yt-dlp's
#     POT framework so yt-dlp auto-requests a token for the web/web_safari
#     clients. 1.3.1 exposes it under yt_dlp_plugins; extractor.py imports
#     that path when the older top-level module is gone.
#   - Rust provider binary v0.8.1 is the token *backend*; it implements
#     BotGuard natively (no Chrome/Node). It is started as
#     `bgutil-pot server --port 4416 --host 127.0.0.1` by start.sh (v0.8.1
#     removed the old --port/--address flags). We run it on
#     127.0.0.1:4416 and point the plugin at it via extractor_args.
#   - The pinned plugin needs a compatibility patch for the yt-dlp nightly in
#     this image and the pinned server: some yt-dlp builds pass the base URL
#     as a string/character list (the plugin indexed it to "h", so it pinged a
#     relative URL and never got a token), and plugin 1.3.1 refuses to run
#     against server 0.8.1 because the majors differ (0.8.1 is the latest
#     server release; its API is compatible). patch_pot_plugin.py applies
#     both fixes idempotently and fails the build if the plugin layout
#     changes, so this can't be silently skipped.
COPY patch_pot_plugin.py /tmp/patch_pot_plugin.py
RUN pip install --no-cache-dir bgutil-ytdlp-pot-provider==1.3.1 \
    && curl -fsSL -o /usr/local/bin/bgutil-pot \
        "https://github.com/jim60105/bgutil-ytdlp-pot-provider-rs/releases/download/v0.8.1/bgutil-pot-linux-x86_64" \
    && chmod +x /usr/local/bin/bgutil-pot \
    && python /tmp/patch_pot_plugin.py

# ---------------------------------------------------------------------------
# COBALT SIDECAR
#
# Cobalt used to be a SEPARATE Render service. That could not work on the free
# tier: Render routes service-to-service traffic internally, straight to the
# spun-down container, which refuses the connection instantly instead of going
# through the public proxy that boots it. So the backend could never wake
# Cobalt, and Instagram only worked right after a manual redeploy. Measured:
# backend -> cold Cobalt failed in 13s (instant refusals), while the identical
# request from OUTSIDE Render woke it in ~15s and succeeded.
#
# Running Cobalt in THIS container removes the problem by construction: there
# is no second service to be asleep. One process group, one cold start, and
# the backend reaches Cobalt over 127.0.0.1, which is always up when we are.
# Measured combined footprint: ~213-231MB peak of the 512MB free tier.
# ---------------------------------------------------------------------------
COPY cobalt /cobalt-build
RUN cd /cobalt-build \
    # Install pnpm directly rather than via `corepack enable`. corepack's
    # signature verification has broken builds before and needs network trust
    # at build time; a pinned npm install is boring and deterministic. The
    # version MUST match cobalt/package.json's packageManager field.
    && npm install -g pnpm@9.6.0 \
    && pnpm --version \
    && pnpm install --prod --frozen-lockfile \
    && pnpm deploy --filter=@imput/cobalt-api --prod /cobalt-api \
    # Cobalt's version-info reads git metadata at startup; the build context
    # excludes .git, so create a minimal valid repo to keep it happy.
    && cd /cobalt-api \
    && git init -q \
    && git config user.email "ci@example.com" \
    && git config user.name "CI" \
    && git add -A \
    && git commit -qm "chore: cobalt deploy snapshot" \
    && git remote add origin https://github.com/imputnet/cobalt.git \
    # Drop the build tree and pnpm store; only /cobalt-api is needed at runtime.
    && rm -rf /cobalt-build /root/.cache/pnpm /root/.local/share/pnpm /pnpm

COPY . .

ENV PORT=8000
ENV POT_PROVIDER_URL=http://127.0.0.1:4416
# The backend talks to the sidecar over loopback. Cobalt needs API_URL to match
# the address it serves tunnels on, or tunnel links come back malformed.
ENV COBALT_PORT=9000
ENV COBALT_URL=http://127.0.0.1:9000
ENV API_URL=http://127.0.0.1:9000/
EXPOSE 8000

RUN chmod +x /app/start.sh
CMD ["/app/start.sh"]
