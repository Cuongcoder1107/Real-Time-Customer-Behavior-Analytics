import time
import json
import random
import uuid
import os
from datetime import datetime, timezone
from kafka import KafkaProducer
from faker import Faker
import pymongo

# --- CẤU HÌNH ---
KAFKA_TOPIC = "clickstream"
KAFKA_SERVER = os.getenv("KAFKA_SERVER", "localhost:9092")

# MongoDB Config
MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"

fake = Faker()

# Kết nối Kafka
producer = KafkaProducer(
    bootstrap_servers=KAFKA_SERVER,
    value_serializer=lambda v: json.dumps(v).encode('utf-8'),
    api_version=(0, 10, 1) 
)

# Kết nối MongoDB
try:
    mongo_client = pymongo.MongoClient(MONGO_URI)
    db = mongo_client[DB_NAME]
    print("✅ Connected to MongoDB.")
except Exception as e:
    print(f"❌ MongoDB Connection Failed: {e}")
    exit(1)

# --- LOAD MASTER DATA ---

def get_products_from_db():
    """Lấy danh sách sản phẩm thực tế từ DB"""
    products = []
    cursor = db["products"].find({}, {"product_id": 1, "category": 1, "pricing": 1, "product_name": 1})
    for doc in cursor:
        products.append({
            "id": doc["product_id"],
            "cat": doc.get("category", "Unknown"),
            "price": doc.get("pricing", {}).get("actual_price", 0),
            "name": doc.get("product_name")
        })
    return products

def get_users_from_db():
    """Lấy danh sách User ID thực tế từ DB"""
    user_ids = []
    cursor = db["customers"].find({}, {"user_id": 1})
    for doc in cursor:
        user_ids.append(doc["user_id"])
    return user_ids

# Load dữ liệu khi khởi động
PRODUCTS = get_products_from_db()
USERS = get_users_from_db()

if not PRODUCTS:
    print("⚠️ Warning: No products in DB. Using fallback.")
    PRODUCTS = [{"id": "P_TEST", "cat": "Test", "price": 1000}]

if not USERS:
    print("⚠️ Warning: No users in DB. Using fallback U1-U100.")
    USERS = [f"U{i}" for i in range(1, 101)]
else:
    print(f"📦 Loaded {len(PRODUCTS)} products and {len(USERS)} users from Database.")

DEVICES = ["mobile", "desktop", "tablet"]
SOURCES = ["organic", "ads", "social", "direct"]

def get_iso_time():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def generate_event(user_id, session_id, event_type, product=None):
    event = {
        "event_id": str(uuid.uuid4()),
        "timestamp": get_iso_time(),
        "user_id": user_id,
        "session_id": session_id,
        "event_type": event_type,
        "properties": {
            "device": random.choice(DEVICES),
            "source": random.choice(SOURCES),
            "ip": fake.ipv4()
        }
    }
    if product:
        event["properties"].update({
            "product_id": product["id"],
            "category": product["cat"],
            "price": product["price"],
            "currency": "VND"
        })
    return event

def simulate_user_session():
    # Lấy User ngẫu nhiên từ danh sách THẬT
    user_id = random.choice(USERS)
    session_id = f"S{uuid.uuid4().hex[:8]}"
    cart = [] 
    
    events = [generate_event(user_id, session_id, "page_view")]

    for _ in range(random.randint(3, 12)):
        product = random.choice(PRODUCTS)
        
        events.append(generate_event(user_id, session_id, "product_view", product))
        
        if random.random() < 0.15:
            events.append(generate_event(user_id, session_id, "add_to_cart", product))
            cart.append(product)
            
        if cart and random.random() < 0.05:
            removed_item = cart.pop()
            events.append(generate_event(user_id, session_id, "remove_from_cart", removed_item))

        if cart and random.random() < 0.05:
            events.append(generate_event(user_id, session_id, "begin_checkout"))
            events.append(generate_event(user_id, session_id, "payment_attempt"))
            
            if random.random() < 0.60:
                # BUG FIX: Gửi toàn bộ cart, không chỉ item cuối
                purchase_event = generate_event(user_id, session_id, "purchase")
                purchase_event["properties"]["product_ids"] = [p["id"] for p in cart]
                purchase_event["properties"]["total_amount"] = sum([p["price"] for p in cart])
                events.append(purchase_event)
                events.append(generate_event(user_id, session_id, "session_end"))
                break 

        time.sleep(random.uniform(0.1, 0.5))

    for event in events:
        p_info = f"| Prod: {event['properties'].get('product_id')}" if 'product_id' in event['properties'] else ""
        print(f"[{event['timestamp']}] {event['event_type']} | User: {user_id} {p_info}")
        producer.send(KAFKA_TOPIC, event)

if __name__ == "__main__":
    print(f"🚀 SYNCED Generator started (Users & Products from MongoDB)...")
    while True:
        simulate_user_session()
        time.sleep(random.uniform(0.5, 2.0))