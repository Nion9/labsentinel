# LabSentinel — runs the dashboard in a container.
# Default command uses --sample so `docker run` works with zero setup;
# mount a config and override CMD for real monitoring.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
# Install everything so all collectors work; comment lines you don't need.
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

EXPOSE 8089
# Real fleet:  docker run -v $PWD/config.yaml:/app/config.yaml ... \
#              labsentinel run --config config.yaml
CMD ["python", "-m", "labsentinel", "run", "--sample", "--host", "0.0.0.0", "--port", "8089"]
