FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

# Layer 1: System packages
RUN apt-get update && apt-get install -y \
    build-essential \
    git \
    curl \
    wget \
    openssh-server \
    vim \
    sudo \
    ca-certificates \
    gnupg \
    docker.io \
    && rm -rf /var/lib/apt/lists/*

# Layer 2: Miniconda (aarch64 for Apple Silicon)
RUN wget -q https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-aarch64.sh -O /tmp/miniconda.sh \
    && bash /tmp/miniconda.sh -b -p /opt/conda \
    && rm /tmp/miniconda.sh \
    && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main \
    && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r \
    && /opt/conda/bin/conda install -y python=3.11 \
    && /opt/conda/bin/conda clean -afy

ENV PATH="/opt/conda/bin:$PATH"

# Layer 3: Node.js 20 via NodeSource
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# Layer 4: SSH config
RUN mkdir -p /var/run/sshd \
    && echo 'root:sandbox' | chpasswd \
    && sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin yes/' /etc/ssh/sshd_config \
    && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication yes/' /etc/ssh/sshd_config

# Layer 5: Claude Code
RUN npm install -g @anthropic-ai/claude-code

# Layer 6: Shell profile — conda init + auto-activate base
RUN /opt/conda/bin/conda init bash \
    && echo 'conda activate base' >> /root/.bashrc

WORKDIR /workspace
EXPOSE 22
CMD ["/usr/sbin/sshd", "-D"]
