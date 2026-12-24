FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY host_bot.py ./
RUN mkdir -p /app/hosted

CMD ["python", "-u", "host_bot.py"]