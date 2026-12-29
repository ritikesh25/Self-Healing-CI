# Image in which untrusted project code runs. It holds no credentials.
FROM python:3.12-slim
RUN pip install --no-cache-dir "pytest>=8,<10" "ruff>=0.9,<1"
WORKDIR /work
