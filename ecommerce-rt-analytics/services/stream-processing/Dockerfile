# [SỬA DÒNG NÀY] Thêm đuôi -bookworm để dùng bản Debian Stable có Java 17
FROM python:3.9-slim-bookworm

# 1. Cài đặt Java (Bắt buộc cho Spark) và các công cụ cơ bản
RUN apt-get update && \
    apt-get install -y openjdk-17-jre-headless procps curl && \
    apt-get clean

# 2. Thiết lập biến môi trường JAVA_HOME
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64

# 3. Cài đặt thư viện Python
COPY requirements.txt /app/requirements.txt
WORKDIR /app
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copy code vào container
COPY app /app/src

# 5. Lệnh chạy mặc định
CMD ["python", "src/streaming_job.py"]