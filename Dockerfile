# PitchPrompt API on Render (free web service). Built from the `deploy` branch, which
# deploy/render/assemble.sh fills with: source + the serve-time datasets as a split
# tarball (GitHub rejects single files over 100 MB). See docs/DECISIONS.md, "Hosting".
FROM python:3.13-slim
WORKDIR /app

COPY pyproject.toml README.md constraints.txt ./
COPY src ./src
RUN pip install --no-cache-dir -c constraints.txt ".[api,ai]"

COPY deploydata ./deploydata
RUN mkdir -p data/processed && cat deploydata/data.tar.gz.part-* | tar -xz --no-same-owner -C data/processed && rm -rf deploydata

ENV IPL_API_CORS_ORIGINS=https://am-create7754.github.io \
    PYTHONUNBUFFERED=1
CMD ["sh", "-c", "uvicorn ipl_intelligence.api.app:app --host 0.0.0.0 --port ${PORT:-10000}"]
