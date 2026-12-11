FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
# Build context is the repository root (see docker-compose.yml / render.yaml).
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/knowledge ./knowledge
# The machine model, so SIMULATOR_MODE=embedded can run the simulator in-process.
COPY simulator/simulator.py ./simulator.py
EXPOSE 8000
# Cloud hosts pass PORT; locally it is 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
