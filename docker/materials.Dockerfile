# Разовая загрузка материалов задачи в общий том при развёртывании
FROM python:3.12-slim
COPY docker/fetch-materials.py /fetch-materials.py
CMD ["python", "/fetch-materials.py"]
