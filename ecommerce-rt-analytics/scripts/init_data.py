import os
import random
import pymongo
from faker import Faker
from datetime import datetime, timezone, timedelta

# Cấu hình kết nối
MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"

# Kết nối Mongo
client = pymongo.MongoClient(MONGO_URI)
db = client[DB_NAME]
fake = Faker()

# === CÁC HẰNG SỐ ===
CATEGORIES = ["Electronics", "Computers&Accessories", "MusicalInstruments", "OfficeProducts", 
              "Home&Kitchen", "HomeImprovement", "Car&Motorbike", "Toys&Games", "Health&PersonalCare"]
LOGIN_METHODS = ["email", "facebook", "google", "phone"]
DEVICES = ["mobile", "tablet", "desktop"]
CAMPAIGNS = ["Black Friday", "Cyber Monday", "Summer Sale", "Flash Sale", "New Year", "Anniversary"]
COUPONS = ["SAVE10", "SAVE20", "FREESHIP", "SPECIAL", "MEMBER", "VIPCODE"]

def get_current_time():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def get_random_past_time(days=365):
    """Sinh thời gian ngẫu nhiên trong quá khứ"""
    past_date = datetime.now(timezone.utc) - timedelta(days=random.randint(0, days))
    return past_date.isoformat().replace("+00:00", "Z")

def init_customers():
    """Tạo hồ sơ khách hàng giả lập khớp 100% Schema thiết kế"""
    customers = []
    for i in range(1, 101):
        user_id = f"U{i}"
        
        # Random một số dữ liệu hành vi
        # Chọn 2-4 cấp 1 category yêu thích (để có nhiều lựa chọn recommendation)
        fav_cats = random.sample(CATEGORIES, k=random.randint(2, 4))
        
        customer = {
            "user_id": user_id,
            
            # 1. Profile (Thông tin định danh) [cite: 593]
            "profile": {
                "name": fake.name(),
                "email": f"user{i}@example.com",
                "phone": fake.phone_number(),
                "gender": random.choice(["male", "female"]),
                "dob": fake.date_of_birth(minimum_age=18, maximum_age=60).isoformat()
            },
            
            # 2. Registration (Thông tin đăng ký) [cite: 600]
            "registration": {
                "created_at": get_random_past_time(days=730), # Đăng ký trong vòng 2 năm qua
                "last_login": get_random_past_time(days=7),    # Vừa login tuần này
                "login_method": random.choice(LOGIN_METHODS)
            },
            
            # 3. Behavior Stats (Thống kê hành vi) [cite: 605]
            "behavior_stats": {
                "total_sessions": random.randint(1, 200),
                "total_orders": random.randint(0, 20),
                "lifetime_value": random.randint(0, 50000000),
                "favorite_categories": fav_cats,
                "preferred_device": random.choice(DEVICES),
                "preferred_time_of_day": random.randint(0, 23)
            },
            
            # 3.5 Purchase History (Lịch sử mua hàng)
            "purchase_history": {
                "total_spent": 0,
                "total_orders": 0,
                "transactions": []
            },
            
            # 4. Marketing (Opt-in/out) [cite: 613]
            "marketing": {
                "allow_email": random.choice([True, False]),
                "allow_push": random.choice([True, False]),
                "allow_sms": random.choice([True, False]),
                "last_campaign_seen": random.choice(CAMPAIGNS) if random.random() > 0.5 else None,
                "last_coupon_used": random.choice(COUPONS) if random.random() > 0.7 else None
            },
            
            # 5. Metadata [cite: 622]
            "metadata": {
                "updated_at": get_current_time()
            }
        }
        customers.append(customer)
    
    col = db["customers"]
    col.delete_many({})
    col.insert_many(customers)
    print(f"✅ Đã cập nhật {len(customers)} khách hàng FULL Schema vào MongoDB")

if __name__ == "__main__":
    print("🚀 Bắt đầu cập nhật dữ liệu nền (Version 2 - Full Schema)...")
    try:
        init_customers()
        print("🎉 Dữ liệu MongoDB đã chính xác tuyệt đối với Thiết kế!")
    except Exception as e:
        print(f"❌ Lỗi: {e}")