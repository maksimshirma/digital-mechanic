# Образ моков для деплоя: код и данные мока приходят из тома /materials, в образе их нет
FROM python:3.12-slim
WORKDIR /materials
COPY docker/mock-requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
CMD ["uvicorn", "mock_ml.app:app", "--host", "0.0.0.0", "--port", "8001"]
