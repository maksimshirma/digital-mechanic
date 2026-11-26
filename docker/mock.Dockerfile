# Образ Mock ML и Mock ТОиР из папки мока заказчика (MOCK_DIR), сам мок не копируется в репозиторий.
# Сборка: контекст docker/, папка мока — дополнительный контекст "mock".
FROM python:3.12-slim

WORKDIR /mock

COPY --from=mock requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Руководства (PDF) мокам не нужны: бэкенд читает их через том MOCK_DIR
COPY --from=mock mock_ml ./mock_ml
COPY --from=mock mock_toir ./mock_toir
COPY --from=mock data ./data

# Сервис выбирается командой: mock_ml.app:app на 8001 или mock_toir.app:app на 8002
CMD ["uvicorn", "mock_ml.app:app", "--host", "0.0.0.0", "--port", "8001"]
