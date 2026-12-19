# CodeGuardian AI - backend image (Phase 8: multi-stage, non-root, pinned deps)
#
# Model artifacts are NOT retrained at build time (an earlier version of
# this Dockerfile did `RUN python -m app.ml.train`, which would silently
# overwrite the reviewed, registry-pinned models with a fresh untested
# retrain on every build). app/models/ is version-controlled and copied
# in as-is - rolling back a model version is "edit app/models/registry.json",
# not a rebuild.

# ---- builder: install into --user site-packages, kept out of the final layer's build cache ----
# No C toolchain needed here - every pinned dependency (including the
# tree-sitter-* packages) ships manylinux/musllinux wheels for both amd64
# and arm64 (verified against PyPI's file listing before writing this).
FROM python:3.12-slim AS builder
WORKDIR /build

COPY requirements-lock.txt .
RUN pip install --no-cache-dir --user -r requirements-lock.txt

# ---- runtime: slim, non-root, only what's needed to run the app ----
FROM python:3.12-slim
WORKDIR /app

RUN groupadd --gid 1000 codeguardian \
    && useradd --uid 1000 --gid codeguardian --shell /usr/sbin/nologin --no-create-home codeguardian

COPY --from=builder /root/.local /home/codeguardian/.local
ENV PATH="/home/codeguardian/.local/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# app/models/ (the version-controlled model registry, see
# app/models/registry.json) comes along as part of this COPY - committed
# artifacts, not generated at build time (see note above).
COPY app ./app

RUN mkdir -p /app/data && chown -R codeguardian:codeguardian /app /home/codeguardian/.local

USER codeguardian

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/api/health/ready', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
