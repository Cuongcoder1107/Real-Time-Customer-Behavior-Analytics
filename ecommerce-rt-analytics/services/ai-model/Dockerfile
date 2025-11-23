FROM python:3.9-slim-bookworm

WORKDIR /app

# Cài đặt thư viện
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy code
COPY model_server.py .

# Chạy server uvicorn tại port 8000
CMD ["uvicorn", "model_server:app", "--host", "0.0.0.0", "--port", "8000"]