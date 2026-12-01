FROM ghcr.io/anomalyco/opencode:2.0.0

# Install Python 3.11
RUN apk add uv
RUN uv python install 3.11
RUN ln -sf /root/.local/share/uv/python/cpython-3.11-linux-x86_64-musl/bin/python3.11 /usr/local/bin/python3.11
RUN ln -sf /root/.local/share/uv/python/cpython-3.11-linux-x86_64-musl/bin/python3.11 /usr/local/bin/python