# Образ API ЛР3 на базі python:3.13.9-slim; секрети не в образі, а в змінних середовища.
FROM python:3.13.9-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# окремий користувач app і його каталог бази SQLite: процес працює не від root
RUN useradd --system app && mkdir -p data && chown app data
USER app
# значення картки — з config.env; змінна середовища (PORT від Render) важливіша за файл
CMD ["python", "server.py", "--env-file", "config.env"]
