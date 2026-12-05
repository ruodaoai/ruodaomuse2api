FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    MUSE2API_HOST=0.0.0.0 \
    MUSE2API_HOME=/app \
    MUSE2API_NO_BROWSER=1 \
    MUSE2API_CHROMIUM=/usr/bin/chromium

RUN apt-get update \
 && apt-get install -y --no-install-recommends chromium ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py engine.py store.py cdp.py config.py proxy.py \
     generation_timing.py thumbnails.py login_manager.py community.py \
     admin.html version.json .env.example ./
COPY extension ./extension
COPY tools ./tools

RUN mkdir -p /app/data
VOLUME ["/app/data"]
EXPOSE 18610
CMD ["python", "run.py"]