# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

LABEL org.opencontainers.image.title="transip-dynamic-dns" \
      org.opencontainers.image.description="Dynamic DNS updater for TransIP A records" \
      org.opencontainers.image.source="https://github.com/frankforpresident/transip-dynamic-dns" \
      org.opencontainers.image.url="https://github.com/frankforpresident/transip-dynamic-dns"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

RUN groupadd --gid 65532 --system app && \
    useradd --uid 65532 --gid 65532 --system --home-dir /nonexistent --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY transip_ddns ./transip_ddns
RUN chmod -R a+rX /opt/venv /app

USER 65532:65532

ENTRYPOINT ["python", "-m", "transip_ddns"]
