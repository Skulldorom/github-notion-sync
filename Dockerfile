FROM python:3.13-slim
WORKDIR /app
COPY sync.py /app/sync.py
USER 65532:65532
ENV PYTHONUNBUFFERED=1
CMD ["python", "/app/sync.py"]
