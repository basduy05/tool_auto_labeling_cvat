FROM python:3.11-slim

# System libraries required by OpenCV & Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 git curl \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/tmp/Ultralytics

WORKDIR $HOME/app

# Install lightweight CPU-only PyTorch first to keep image small & fast to build
RUN pip install --no-cache-dir --user \
    torch torchvision --index-url https://download.pytorch.org/whl/cpu

COPY --chown=user requirements.txt ./
COPY --chown=user requirements ./requirements
RUN pip install --no-cache-dir --user -r requirements.txt segno

# Copy application source
COPY --chown=user . .

# Download and hash-verify ACE Web Runtime (YOLO11s + PAL5 models & policies)
RUN python tools/ace_web_runtime.py

# Ensure runtime scratch directories exist and are writable
RUN mkdir -p scratch/landing_data scratch/ace_studio

EXPOSE 7860
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "7860"]
