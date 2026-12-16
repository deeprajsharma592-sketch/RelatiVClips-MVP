FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir jarvislabs==0.2.20
COPY backend/services/jarvis_compute.py /app/controller.py
USER 1001:1001
CMD ["python", "-u", "/app/controller.py"]
