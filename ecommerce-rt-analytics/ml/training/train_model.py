import os
import pandas as pd
import numpy as np
import mlflow
import mlflow.sklearn
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_score

# --- CẤU HÌNH ---
# MLflow server (đang chạy docker)
MLFLOW_TRACKING_URI = "http://localhost:5000"
# Cấu hình MinIO S3 để MLflow lưu file model
os.environ["MLFLOW_S3_ENDPOINT_URL"] = "http://localhost:9000"
os.environ["AWS_ACCESS_KEY_ID"] = "minioadmin"
os.environ["AWS_SECRET_ACCESS_KEY"] = "minioadmin"

def generate_dummy_data(n_samples=2000):
    """
    Sinh dữ liệu giả lập để train model.
    Trong thực tế, hàm này sẽ đọc từ file Parquet trên MinIO.
    """
    np.random.seed(42)
    
    # Feature: Xem nhiều, Thêm giỏ, Thời gian xem
    total_views = np.random.poisson(lam=5, size=n_samples)
    cart_count = np.random.poisson(lam=1, size=n_samples)
    session_duration = total_views * np.random.uniform(10, 60, size=n_samples)
    
    # Label: Logic đơn giản để tạo ground truth
    logits = -3 + 0.5*total_views + 2.0*cart_count + 0.01*session_duration
    probs = 1 / (1 + np.exp(-logits))
    is_purchased = (np.random.rand(n_samples) < probs).astype(int)
    
    df = pd.DataFrame({
        "total_views": total_views,
        "cart_count": cart_count,
        "session_duration": session_duration,
        "is_purchased": is_purchased
    })
    return df

def train():
    print("🚀 Đang kết nối MLflow...")
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment("Ecommerce_Conversion_Prediction")

    # 1. Chuẩn bị dữ liệu
    print("📊 Đang sinh dữ liệu training mẫu...")
    df = generate_dummy_data()
    X = df[["total_views", "cart_count", "session_duration"]]
    y = df["is_purchased"]
    
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    # 2. Bắt đầu MLflow Run
    with mlflow.start_run():
        print("🧠 Đang huấn luyện model Logistic Regression...")
        model = LogisticRegression()
        model.fit(X_train, y_train)
        
        # Đánh giá
        predictions = model.predict(X_test)
        acc = accuracy_score(y_test, predictions)
        prec = precision_score(y_test, predictions)
        
        print(f"✅ Kết quả: Accuracy={acc:.2f}, Precision={prec:.2f}")
        
        # 3. Log Metrics & Model vào MLflow
        mlflow.log_metric("accuracy", acc)
        mlflow.log_metric("precision", prec)
        
        # Log model và đăng ký tên
        mlflow.sklearn.log_model(
            sk_model=model,
            artifact_path="conversion_model",
            registered_model_name="ConversionPredictionModel"
        )
        print("💾 Đã lưu model vào MLflow Registry thành công!")

if __name__ == "__main__":
    try:
        train()
    except Exception as e:
        print(f"❌ Lỗi: {e}")