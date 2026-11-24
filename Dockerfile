# Dev/test environment: Mininet + traffic tools + Python tooling.
# Mininet needs Linux network namespaces, so everything runs in here (see README).
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        mininet \
        bridge-utils \
        iproute2 \
        iputils-ping \
        net-tools \
        ethtool \
        iperf \
        iperf3 \
        tcpdump \
        git \
        python3 \
        python3-pip \
        python3-pytest \
        python3-matplotlib \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages ruff

# The repo is bind-mounted from the host with a different owner; let git read it so each
# results/meta.json records the commit it was produced from.
RUN git config --system --add safe.directory /work

ENV PYTHONPATH=/work/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /work
CMD ["bash"]
