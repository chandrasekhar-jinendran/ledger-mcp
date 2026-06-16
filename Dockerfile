# Ledger MCP — governed expense tools for Claude, as a reproducible stdio MCP server.
#
# This packages the server so any MCP client can launch it with `docker run -i`
# instead of a local Python venv. It speaks the MCP **stdio** transport, so the
# container MUST be run with -i (interactive stdin) and WITHOUT -t (no TTY).
#
#   docker build -t ledger-mcp .
#   docker run -i --rm -v ledger-data:/data ledger-mcp
#
FROM python:3.12-slim

# stdio transport: never buffer stdout, or the client hangs waiting for frames.
# Keep the image clean of .pyc files and put src/ on the import path.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    LEDGER_MCP_DATA_DIR=/data

WORKDIR /app

# Install only the runtime dependency (matches pyproject's `dependencies`).
# pytest et al. are dev-only and deliberately kept out of the deploy image.
RUN pip install --no-cache-dir "mcp>=1.6"

# App source.
COPY src/ ./src/

# Persist the SQLite ledger + audit log outside the container's writable layer,
# so the data survives `--rm` and image rebuilds when mounted as a volume.
RUN mkdir -p /data
VOLUME ["/data"]

# Launch the server over stdio — what an MCP client connects to.
ENTRYPOINT ["python", "-m", "ledger_mcp.server"]
