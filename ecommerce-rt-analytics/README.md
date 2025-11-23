# E-Commerce Real-Time Analytics & AI System

Hệ thống phân tích hành vi khách hàng thời gian thực, tích hợp AI để dự đoán khả năng mua hàng và tự động hóa Marketing.

## Giới thiệu
Dự án này mô phỏng một nền tảng thương mại điện tử xử lý dữ liệu lớn (Big Data) theo thời gian thực. Hệ thống thu thập từng cú click của người dùng, xử lý qua Spark Streaming, lưu trữ vào Data Lake, và sử dụng mô hình Machine Learning để dự đoán xem khách có mua hàng hay không, từ đó gửi Voucher khuyến mãi tức thì.

## Kiến trúc Hệ thống

Luồng dữ liệu (Pipeline):
1. Ingestion: Python Generator giả lập hành vi User -> Kafka.
2. Processing: Spark Streaming đọc Kafka, tính toán chỉ số (Views, Cart) và quản lý Session State.
3. Storage:
   - Redis: Lưu trữ nóng (Hot Data) - Trạng thái phiên, kết quả dự đoán.
   - MinIO (S3): Lưu trữ lạnh (Cold Data) - Data Lake (Parquet) phục vụ Training.
   - MongoDB: Lưu trữ dữ liệu nền (Product Catalog, User Profile).
4. Intelligence (AI):
   - MLflow: Quản lý vòng đời mô hình.
   - Scikit-learn: Training mô hình Logistic Regression.
   - FastAPI: Serving mô hình dưới dạng API Real-time.
5. Action: Marketing Engine tự động gửi Voucher nếu User quan tâm nhưng dự đoán không mua.
6. Visualization: Streamlit Dashboard theo dõi chỉ số thời gian thực.

## Tech Stack

Core: Docker, Docker Compose
Message Broker: Apache Kafka, Zookeeper
Processing: Apache Spark (PySpark Structured Streaming)
Database: Redis (Cache), MongoDB (NoSQL), MinIO (Object Storage)
AI/ML: MLflow, Scikit-learn, Pandas, FastAPI
Frontend: Streamlit (Python)

## Cấu trúc Thư mục

```text
ecommerce-rt-analytics/
├── config/                 # Cấu hình Kafka, Spark
├── data_lake/              # (Local Mapping) Dữ liệu Parquet
├── docker/                 # Config Docker từng service
├── ml/                     # Code Training AI
│   ├── training/train_model.py
│   └── registry/           # MLflow artifact (S3 mapped)
├── services/               # Microservices
│   ├── ai-model/           # FastAPI Inference Server
│   ├── dashboard-web/      # Streamlit Dashboard
│   ├── event-generator/    # Script sinh dữ liệu giả lập
│   ├── marketing-engine/   # Logic gửi Voucher tự động
│   └── stream-processing/  # Spark Job
├── scripts/                # Script tiện ích (Init DB)
├── storage/                # Docker Volumes (Data persistence)
├── docker-compose.yml      # File khởi chạy toàn bộ hạ tầng
└── README.md