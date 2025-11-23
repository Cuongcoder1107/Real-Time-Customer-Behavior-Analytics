import os
import redis
import pymongo
import mlflow.pyfunc
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import random

# --- CẤU HÌNH ---
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
os.environ["MLFLOW_S3_ENDPOINT_URL"] = os.getenv("MLFLOW_S3_ENDPOINT_URL", "http://minio:9000")
os.environ["AWS_ACCESS_KEY_ID"] = os.getenv("AWS_ACCESS_KEY_ID", "minioadmin")
os.environ["AWS_SECRET_ACCESS_KEY"] = os.getenv("AWS_SECRET_ACCESS_KEY", "minioadmin")

REDIS_HOST = os.getenv("REDIS_HOST", "redis") 
REDIS_PORT = 6379
MONGO_URI = "mongodb://admin:adminpassword@mongodb:27017/"
DB_NAME = "ecommerce_db"

MODEL_NAME = "ConversionPredictionModel"
MODEL_VERSION = "1" # Dùng version 1 đã được train

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

model = None
r = None
db = None

# --- INIT ---
@app.on_event("startup")
def startup_event():
    global model, r, db
    print("🔄 AI Service Starting...")
    
    # 1. Model
    try:
        model_uri = f"models:/{MODEL_NAME}/{MODEL_VERSION}"
        model = mlflow.pyfunc.load_model(model_uri)
        print("✅ Model loaded.")
    except Exception as e:
        print(f"⚠️ Model load failed: {e}")

    # 2. Redis
    try:
        r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        r.ping()
        print(f"✅ Redis connected.")
    except Exception as e:
        print(f"❌ Redis failed: {e}")
        r = None

    # 3. Mongo
    try:
        client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
        client.server_info()
        db = client[DB_NAME]
        print("✅ MongoDB connected.")
    except Exception as e:
        print(f"❌ MongoDB failed: {e}")
        db = None

# --- MODELS ---
class PredictionRequest(BaseModel):
    total_views: int
    cart_count: int
    session_duration: float

class ProductRecommendation(BaseModel):
    product_id: str
    name: str
    price: float
    reason: str
    image_url: Optional[str] = None

# --- ROUTES ---

@app.get("/health")
def health():
    return {"status": "ok", "redis": r is not None, "mongo": db is not None}

@app.post("/predict")
def predict(req: PredictionRequest):
    if not model:
        raise HTTPException(status_code=503, detail="Model chưa sẵn sàng")
    
    # Tạo DataFrame từ dữ liệu đầu vào (phải đúng tên cột như lúc train)
    input_data = pd.DataFrame([{
        "total_views": req.total_views,
        "cart_count": req.cart_count,
        "session_duration": req.session_duration
    }])
    
    try:
        # Dự đoán
        prediction = model.predict(input_data)
        # prediction[0] trả về 0 hoặc 1
        return {"user_will_buy": int(prediction[0])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/recommend/{session_id}", response_model=List[ProductRecommendation])
def recommend(session_id: str):
    print(f"🔍 Request recommend for session: {session_id}")
    
    if r is None or db is None:
        return []

    recommendations = []
    seen_products = set()

    try:
        # --- BƯỚC 0: LẤY PREDICTION & XÁC ĐỊNH STRATEGY ---
        session_key = f"session:{session_id}"
        session_data = r.hgetall(session_key) or {}
        
        # Lấy prediction score để điều chỉnh gợi ý
        try:
            prediction = int(session_data.get("prediction", 0))
        except:
            prediction = 0
        
        # Xác định strategy dựa trên prediction
        if prediction > 0:  # HIGH conversion probability
            recommendation_strategy = "premium"  # Gợi ý sản phẩm cao giá
            strategy_reason = "🌟 Sản phẩm cao cấp được khuyên dùng"
            print(f"🚀 Strategy: PREMIUM (Prediction: HIGH)")
        elif prediction == 0:  # NO prediction yet
            recommendation_strategy = "balanced"  # Gợi ý cân bằng
            strategy_reason = "✨ Sản phẩm phổ biến"
            print(f"⚖️ Strategy: BALANCED (Prediction: N/A)")
        else:  # NEGATIVE prediction (low conversion)
            recommendation_strategy = "incentive"  # Gợi ý sản phẩm có discount
            strategy_reason = "🎁 Sản phẩm ưu đãi đặc biệt"
            print(f"💰 Strategy: INCENTIVE (Prediction: LOW)")
        
        # --- BƯỚC 1: LẤY CONTEXT TỪ REDIS ---
        user_id = session_data.get("user_id")
        
        revisit_key = f"revisit:{session_id}"
        user_interests = r.hgetall(revisit_key) or {}
        
        # Tìm sản phẩm xem nhiều nhất (Contextual Basis)
        most_viewed_pid = None
        max_view = 0
        for pid, count in user_interests.items():
            try:
                cnt = int(count)
                if cnt > max_view:
                    max_view = cnt
                    most_viewed_pid = pid
            except: pass

        # --- LOGIC 1: SESSION-BASED (Contextual - Sản phẩm tương tự) ---
        if most_viewed_pid:
            try:
                target_product = db.products.find_one({"product_id": most_viewed_pid})
                if target_product:
                    cat = target_product.get("category")
                    
                    # Lọc dựa trên strategy
                    if recommendation_strategy == "premium":
                        # PREMIUM: Lọc sản phẩm cao giá (>80% giá lớn nhất)
                        max_price = db.products.find_one({}, sort=[("pricing.actual_price", -1)])
                        if max_price:
                            threshold = float(max_price.get("pricing", {}).get("actual_price", 0)) * 0.8
                            sim_products = db.products.find({
                                "category": cat,
                                "product_id": {"$ne": most_viewed_pid},
                                "pricing.actual_price": {"$gte": threshold}
                            }).limit(2)
                        else:
                            sim_products = db.products.find(
                                {"category": cat, "product_id": {"$ne": most_viewed_pid}}
                            ).limit(2)
                    elif recommendation_strategy == "incentive":
                        # INCENTIVE: Lọc sản phẩm có discount
                        sim_products = db.products.find({
                            "category": cat,
                            "product_id": {"$ne": most_viewed_pid},
                            "pricing.discount_percentage": {"$gt": 0}
                        }).sort("pricing.discount_percentage", -1).limit(2)
                        if sim_products.count() == 0:
                            # Fallback: lấy sản phẩm giá thấp
                            sim_products = db.products.find(
                                {"category": cat, "product_id": {"$ne": most_viewed_pid}}
                            ).sort("pricing.actual_price", 1).limit(2)
                    else:
                        # BALANCED: sản phẩm bình thường
                        sim_products = db.products.find(
                            {"category": cat, "product_id": {"$ne": most_viewed_pid}}
                        ).limit(2)
                    
                    for p in sim_products:
                        pid = p["product_id"]
                        if pid not in seen_products:
                            # Thêm thông tin discount nếu có
                            discount = float(p.get("pricing", {}).get("discount_percentage", 0))
                            discount_text = f" (-{int(discount)}%)" if discount > 0 else ""
                            
                            recommendations.append(ProductRecommendation(
                                product_id=pid,
                                name=p.get("product_name", "Unknown"),
                                price=float(p.get("pricing", {}).get("actual_price", 0)),
                                reason=f"{strategy_reason} • Tương tự {target_product.get('product_name')}{discount_text}",
                                image_url=p.get("media", {}).get("img_link")
                            ))
                            seen_products.add(pid)
            except Exception as e:
                print(f"⚠️ Contextual Logic Error: {e}")

        # --- LOGIC 2: USER-BASED (Personalized History) ---
        # Gợi ý dựa trên sở thích dài hạn của User
        if user_id and len(recommendations) < 4:
            try:
                customer = db.customers.find_one({"user_id": user_id})
                if customer:
                    cust_name = customer.get('profile', {}).get('name', 'bạn')
                    fav_cats = customer.get("behavior_stats", {}).get("favorite_categories", [])
                    
                    if fav_cats:
                        # Lọc dựa trên strategy
                        if recommendation_strategy == "premium":
                            # PREMIUM: Sản phẩm cao giá từ danh mục yêu thích
                            max_price = db.products.find_one({}, sort=[("pricing.actual_price", -1)])
                            if max_price:
                                threshold = float(max_price.get("pricing", {}).get("actual_price", 0)) * 0.75
                                fav_products = db.products.find({
                                    "category": {"$in": fav_cats},
                                    "product_id": {"$nin": list(seen_products)},
                                    "pricing.actual_price": {"$gte": threshold}
                                }).limit(2)
                            else:
                                fav_products = db.products.find({
                                    "category": {"$in": fav_cats},
                                    "product_id": {"$nin": list(seen_products)}
                                }).limit(2)
                        elif recommendation_strategy == "incentive":
                            # INCENTIVE: Sản phẩm có discount từ danh mục yêu thích
                            fav_products = db.products.find({
                                "category": {"$in": fav_cats},
                                "product_id": {"$nin": list(seen_products)},
                                "pricing.discount_percentage": {"$gt": 0}
                            }).sort("pricing.discount_percentage", -1).limit(2)
                            if fav_products.count() == 0:
                                # Fallback: sản phẩm giá thấp
                                fav_products = db.products.find({
                                    "category": {"$in": fav_cats},
                                    "product_id": {"$nin": list(seen_products)}
                                }).sort("pricing.actual_price", 1).limit(2)
                        else:
                            # BALANCED: sản phẩm bình thường từ danh mục yêu thích
                            fav_products = db.products.find({
                                "category": {"$in": fav_cats},
                                "product_id": {"$nin": list(seen_products)}
                            }).limit(2)
                        
                        for p in fav_products:
                            pid = p["product_id"]
                            if pid not in seen_products:
                                # Thêm thông tin discount
                                discount = float(p.get("pricing", {}).get("discount_percentage", 0))
                                discount_text = f" (-{int(discount)}%)" if discount > 0 else ""
                                rating = float(p.get("rating", {}).get("average_rating", 0))
                                rating_text = f" ⭐ {rating}" if rating > 0 else ""
                                
                                recommendations.append(ProductRecommendation(
                                    product_id=pid,
                                    name=p.get("product_name", "Unknown"),
                                    price=float(p.get("pricing", {}).get("actual_price", 0)),
                                    reason=f"Gợi ý riêng cho {cust_name}{discount_text}{rating_text}",
                                    image_url=p.get("media", {}).get("img_link")
                                ))
                                seen_products.add(pid)
            except Exception as e:
                print(f"⚠️ User-based Logic Error: {e}")

        # --- LOGIC 3: TRENDING (Fallback/Global Popularity) ---
        if len(recommendations) < 5:
            try:
                if r.exists("trending_products"):
                    trending = r.zrevrange("trending_products", 0, 4)
                    for pid in trending:
                        if pid not in seen_products and len(recommendations) < 5:
                            p = db.products.find_one({"product_id": pid})
                            if p:
                                recommendations.append(ProductRecommendation(
                                    product_id=pid,
                                    name=p.get("product_name", "Unknown"),
                                    price=float(p.get("pricing", {}).get("actual_price", 0)),
                                    reason="🔥 Đang Hot",
                                    image_url=p.get("media", {}).get("img_link")
                                ))
                                seen_products.add(pid)
            except Exception as e:
                 print(f"⚠️ Trending Logic Error: {e}")

        # Fallback: Random nếu không có gì cả
        if not recommendations:
            print("ℹ️ Fallback to Random Recommendation")
            try:
                random_products = db.products.aggregate([{"$sample": {"size": 3}}])
                for p in random_products:
                    pid = p["product_id"]
                    if pid not in seen_products:
                        recommendations.append(ProductRecommendation(
                            product_id=pid,
                            name=p.get("product_name"),
                            price=float(p.get("pricing", {}).get("actual_price", 0)),
                            reason="Gợi ý chung",
                            image_url=p.get("media", {}).get("img_link")
                        ))
            except: pass
                    
    except Exception as e:
        print(f"❌ Critical Recommendation Error: {e}")
        return []

    return recommendations


@app.get("/user-profile/{user_id}")
def get_user_profile(user_id: str):
    """
    Lấy hồ sơ người dùng với lịch sử mua hàng và gợi ý cá nhân hóa
    """
    print(f"📋 Request user profile: {user_id}")
    
    if db is None:
        return {"error": "Database not connected"}
    
    try:
        customer = db.customers.find_one({"user_id": user_id})
        if not customer:
            return {"error": f"User {user_id} not found"}
        
        # Lấy thông tin cơ bản
        profile = customer.get("profile", {})
        behavior_stats = customer.get("behavior_stats", {})
        
        # Lấy lịch sử mua hàng
        purchase_history = customer.get("purchase_history", {})
        transactions = purchase_history.get("transactions", [])
        total_spent = purchase_history.get("total_spent", 0)
        
        purchase_details = []
        if transactions:
            # Transactions chứa date và amount
            for txn in transactions[-5:]:  # Last 5 transactions
                purchase_details.append({
                    "date": str(txn.get("date", "")),
                    "amount": float(txn.get("amount", 0)),
                    "description": f"Purchase transaction"
                })
        
        # Nếu không có transaction details, hiển thị tổng
        if not purchase_details and total_spent > 0:
            purchase_details.append({
                "date": "Multiple transactions",
                "amount": total_spent,
                "description": f"Total spent: {total_spent:,.0f}đ"
            })
        
        # Generate personalized recommendations
        fav_categories = behavior_stats.get("favorite_categories", [])
        recommendations = []
        
        # Lấy danh sách product đã mua để exclude
        purchased_product_ids = []
        for txn in transactions:
            # Nếu có product_ids trong transaction (nếu được lưu), thêm vào
            if "product_ids" in txn:
                purchased_product_ids.extend(txn.get("product_ids", []))
        
        if fav_categories:
            for cat in fav_categories[:2]:
                # Category có thể là đường dẫn đầy đủ (cấp 1|cấp 2|...), 
                # tìm sản phẩm bắt đầu với cấp 1 category
                products = list(db.products.aggregate([
                    {"$match": {
                        "category": {"$regex": f"^{cat}(\\||$)"},
                        "product_id": {"$nin": purchased_product_ids}
                    }},
                    {"$sample": {"size": 1}}
                ]))
                
                for p in products:
                    recommendations.append({
                        "product_id": p["product_id"],
                        "name": p.get("product_name", "Unknown"),
                        "price": float(p.get("pricing", {}).get("actual_price", 0)),
                        "reason": f"Từ danh mục yêu thích: {cat}",
                        "image_url": p.get("media", {}).get("img_link")
                    })
        
        # Email preferences
        preferences = customer.get("preferences", {})
        
        return {
            "user_id": user_id,
            "email": profile.get("email", "N/A"),
            "name": profile.get("name", "User"),
            "total_orders": len(transactions),
            "total_spent": total_spent,
            "favorite_category": fav_categories[0] if fav_categories else "N/A",
            "purchase_history": purchase_details,
            "recommendations": recommendations[:3],
            "email_notifications": preferences.get("email_recommendations", True)
        }
    
    except Exception as e:
        print(f"❌ User profile error: {e}")
        return {"error": str(e)}


@app.get("/fbt-recommendations/{product_id}")
def get_fbt_recommendations(product_id: str):
    """
    Lấy danh sách sản phẩm "Frequently Bought Together" (FBT)
    """
    print(f"📦 Request FBT for product: {product_id}")
    
    if r is None or db is None:
        return {"error": "Service not connected"}
    
    try:
        recommendations = []
        
        # Lấy FBT candidates từ Redis
        fbt_candidates = r.zrevrange(f"fbt_candidates:{product_id}", 0, 4, withscores=True)
        
        for pid, score in fbt_candidates:
            product = db.products.find_one({"product_id": pid})
            if product:
                recommendations.append({
                    "product_id": pid,
                    "name": product.get("product_name", "Unknown"),
                    "price": float(product.get("pricing", {}).get("actual_price", 0)),
                    "reason": f"Thường mua kèm (chọn {int(score)} lần)",
                    "image_url": product.get("media", {}).get("img_link"),
                    "score": int(score)
                })
        
        return {"fbt_count": len(recommendations), "products": recommendations}
    
    except Exception as e:
        print(f"❌ FBT recommendation error: {e}")
        return {"error": str(e)}


@app.post("/trigger-email/{user_id}")
def trigger_email(user_id: str, email_type: str = "personalized_recommendations"):
    """
    Trigger gửi email cho user
    email_type: 'personalized_recommendations', 'abandoned_cart', 'fbt'
    """
    from datetime import datetime
    import json
    
    print(f"📧 Trigger email for {user_id}: {email_type}")
    
    try:
        # Push task vào queue
        task = {
            "type": email_type,
            "user_id": user_id,
            "timestamp": str(datetime.now())
        }
        r.rpush("pending_emails", json.dumps(task))
        
        return {"status": "success", "message": f"Email {email_type} queued for {user_id}"}
    
    except Exception as e:
        print(f"❌ Email trigger error: {e}")
        return {"error": str(e)}


@app.get("/recommendation-analytics")
def get_recommendation_analytics():
    """
    Lấy analytics về recommendation performance
    """
    from datetime import datetime
    
    try:
        analytics = {
            "total_sessions": len(r.keys("session:*")),
            "total_recommendations_sent": int(r.get("total_recommendations_sent") or 0),
            "total_conversions": int(r.get("total_conversions") or 0),
            "fbt_tracked_pairs": r.hlen("fbt_pairs"),
            "trending_products_count": r.zcard("trending_products"),
            "pending_emails": r.llen("pending_emails"),
            "timestamp": str(datetime.now())
        }
        return analytics
    except Exception as e:
        print(f"❌ Analytics error: {e}")
        return {"error": str(e)}