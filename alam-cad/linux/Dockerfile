# ALAM CAD developer toolchain, not a precompiled application or distributable runtime.
# Build context: this directory only. No repo history, credentials, projects, or host files in image.
FROM ubuntu:24.04
COPY ubuntu-24.04-amd64.packages /tmp/alam-build-packages
RUN apt-get update && DEBIAN_FRONTEND=noninteractive xargs -r apt-get install -y --no-install-recommends < /tmp/alam-build-packages \
    && apt-get clean
WORKDIR /src
