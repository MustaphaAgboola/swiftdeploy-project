# ── Stage 1: dependency builder ───────────────────────────────────────────────
FROM python:3.12-alpine AS builder

WORKDIR /build

# install only what's needed to compile wheels
RUN apk add --no-cache gcc musl-dev libffi-dev

COPY requirements.txt .
RUN pip install --upgrade pip \
 && pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt


# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.12-alpine AS runtime

# non-root user
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

WORKDIR /app

# copy pre-built wheels and install without build tools
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels /wheels/* \
 && rm -rf /wheels

COPY main.py .

# drop all capabilities at runtime (enforced in compose, but belt-and-braces)
# set ownership
RUN chown -R appuser:appgroup /app

USER appuser

# env defaults (overridden by docker-compose)
ENV MODE=stable \
    APP_VERSION=1.0.0 \
    APP_PORT=3000

EXPOSE 3000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://localhost:${APP_PORT}/healthz || exit 1

CMD ["sh", "-c", "python main.py"]