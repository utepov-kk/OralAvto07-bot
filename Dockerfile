FROM python:3.12-slim-bookworm
WORKDIR /app
RUN pip install --no-cache-dir httpx==0.28.1 playwright==1.56.0 && python -m playwright install --with-deps chromium
COPY bot.py trade.py template.html ./
CMD ["python", "-u", "bot.py"]
