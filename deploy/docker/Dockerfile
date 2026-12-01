FROM python:3.11-alpine

# tzdata enables IANA TIMEZONE values (e.g. America/New_York); falls back to GMT if unset
RUN apk add --no-cache tzdata

WORKDIR /app

COPY bot.py ./
COPY babyfeedbot ./babyfeedbot

RUN mkdir -p /data

ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/data

VOLUME ["/data"]

CMD ["python3", "-u", "bot.py"]
