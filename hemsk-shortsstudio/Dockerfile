# Stage 1: Build native ARM64 rust-motion CLI binary
FROM --platform=linux/arm64 rust:1-bookworm AS rust-builder
RUN cargo install --locked rust-motion-cli

# Stage 2: Lightweight ARM64 runtime (No Chromium!)
FROM --platform=linux/arm64 node:22-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    NODE_ENV=production

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    python3 \
    git \
    curl \
    ca-certificates \
    dumb-init \
    fonts-noto-core \
    fonts-noto-color-emoji \
    fonts-noto-sans-tamil \
    && rm -rf /var/lib/apt/lists/*

COPY --from=rust-builder /usr/local/cargo/bin/rust-motion /usr/local/bin/rust-motion

WORKDIR /app

COPY package*.json ./
RUN npm install --omit=dev \
    && npm install -g opencode-ai@latest

COPY . .

RUN mkdir -p /app/data/topics /app/data/audio /app/data/output /app/data/projects /app/data/home/.config/opencode \
    && chown -R 1000:1000 /app

USER 1000:1000
EXPOSE 20135

ENTRYPOINT ["dumb-init", "--"]
CMD ["node", "server.js"]
