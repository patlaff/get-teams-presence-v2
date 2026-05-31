FROM python:3.12-slim AS builder

WORKDIR /build
COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-cache-dir hatchling && pip install --no-cache-dir .


FROM python:3.12-slim

# Non-root user for runtime
RUN useradd -r -u 1000 -s /bin/false appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin/teams-presence /usr/local/bin/teams-presence

# Token cache lives in a dedicated volume-mountable directory
RUN mkdir /data && chown appuser /data
ENV TOKEN_CACHE_PATH=/data/token_cache

USER appuser
EXPOSE 8080

CMD ["teams-presence"]
