# =============================================================================
# Hytton MAS BLE Service - Docker Image
# Version: 1.2 | February 2026
#
# Multi-arch: builds for both amd64 (dev/test) and arm64 (Raspberry Pi)
#
# Modes:
#   simulate (default) - TCP simulation server on port 9001
#   ble                - Real BLE hardware (requires --privileged)
#
# Build (native):
#   docker build -t hytton-mas-ble .
#
# Build (Raspberry Pi arm64 from Mac/PC):
#   docker buildx build --platform linux/arm64 -t hytton-mas-ble:arm64 --load .
#
# Run (simulation):
#   docker run -p 9001:9001 hytton-mas-ble
#
# Run (real BLE on Raspberry Pi):
#   docker run -d --privileged --net=host \
#     -v /var/run/dbus:/var/run/dbus \
#     -e BLE_MODE=ble \
#     --restart unless-stopped \
#     hytton-mas-ble:arm64
# =============================================================================

FROM python:3.11-slim-bookworm

LABEL maintainer="Kannan Sivasankara Pandian <k.pandian@hytton.com>"
LABEL description="Hytton MAS BLE Peripheral Service for DIAMPS project"
LABEL version="1.2"

# Install system dependencies for both modes
RUN apt-get update && apt-get install -y --no-install-recommends \
    bluetooth \
    bluez \
    dbus \
    libdbus-1-dev \
    libglib2.0-dev \
    python3-dbus \
    python3-gi \
    && rm -rf /var/lib/apt/lists/*

# Make apt-installed Python packages (dbus, gi) visible to the Docker Python.
# apt installs to /usr/lib/python3/dist-packages/ but the Docker base image's
# Python 3.11 only looks at /usr/local/lib/python3.11/site-packages/.
ENV PYTHONPATH=/usr/lib/python3/dist-packages

# Create app directory
WORKDIR /app

# Copy application files
COPY hytton_ble_service.py .
COPY ble_simulator.py .
COPY ble_test_client.py .
COPY entrypoint.sh .

RUN chmod +x entrypoint.sh

# Default to simulation mode
ENV BLE_MODE=simulate

# TCP simulator port
EXPOSE 9001

# Health check (simulation mode)
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python3 -c "import socket; s=socket.socket(); s.settimeout(2); s.connect(('localhost',9001)); s.close()" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
