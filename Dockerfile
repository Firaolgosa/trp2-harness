# trp2-harness: the Verified Delivery Harness as one container (Sim Hours sandbox, Final 2).
# Serves the factory front door (MCP, contract v1) on $PORT; builds, gates and runs products inside.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# wheels/ (optional, filled by `pip download ... -d wheels`) lets the image build offline on a poor link.
COPY wheels/ ./wheels/
RUN if ls wheels/*.whl >/dev/null 2>&1; then pip install --no-cache-dir --no-index --find-links wheels -r requirements.txt; \
    else pip install --no-cache-dir --timeout 120 --retries 10 -r requirements.txt; fi && rm -rf wheels

# Harness, product templates and holdout checks. No secrets: .env is never copied (.dockerignore).
COPY run.py ./
COPY harness ./harness
COPY products ./products
COPY checks ./checks

ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    LLM_CONCURRENCY=4 \
    DECIDE_VOTES=2 \
    APPROVAL_POLL_S=20 \
    GIT_TERMINAL_PROMPT=0

# Working files go to SIMHOURS_WORKDIR when Sim Hours sets it, else /work.
RUN mkdir -p /work && useradd -m -u 10001 harness && chown -R harness /work /app
USER harness
VOLUME ["/work"]
EXPOSE 8080

ENTRYPOINT ["/usr/bin/tini", "--", "sh", "-c", "export HARNESS_DATA=\"${SIMHOURS_WORKDIR:-/work}\"; mkdir -p \"$HARNESS_DATA\"; exec python /app/run.py http"]
