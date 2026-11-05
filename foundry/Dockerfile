# Foundry — Cedar-routed multi-model inference pool
# Build context must be the repo root (not foundry/), so this Dockerfile
# can COPY the full src/ tree for the editable helix-adapter install.
#
#   docker build -f foundry/Dockerfile -t helix-foundry .

FROM python:3.12-slim

WORKDIR /app

# System deps: cedar_python needs a Rust toolchain-built wheel; it ships
# prebuilt wheels for standard manylinux targets, so no compiler needed
# here — just certs for outbound TLS to whichever deployment's endpoint.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install the package first (better layer caching — only re-runs on
# dependency changes, not on every foundry.py edit)
COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install --no-cache-dir -e ".[widget]"

# Now the Foundry app itself
COPY foundry/ ./foundry/

# The container runs the package, not the file. `python3 foundry.py` from inside foundry/ worked
# only because the script's own directory was on sys.path, which is the same accident that made
# `import foundry` ambiguous (module vs namespace package) and made `pytest tests/` fail at
# collection. `-m foundry.foundry` is the invocation the test suite now exercises.
WORKDIR /app

ENV HELIX_DEPLOYMENT=ollama-local
ENV PYTHONUNBUFFERED=1
ENV HELIX_BIND_HOST=0.0.0.0
# TODO: Implement proper secret management (Vault/Secrets Manager)
# For now, API key database lives in the mounted volume at /root/.helix
ENV FOUNDRY_KEYS_DB=/root/.helix/foundry_keys.db

EXPOSE 8800

CMD ["python3", "-m", "foundry.foundry", "8800"]
