FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot/ ./bot/
COPY .claude/ ./.claude/

# data.json shu yerda saqlanadi — volume ulang, aks holda konteyner
# o'chganda barcha vazifa/kayfiyat/seriya ma'lumotlari yo'qoladi.
ENV DATA_FILE=/data/data.json
VOLUME ["/data"]

CMD ["python", "-m", "bot.main"]
