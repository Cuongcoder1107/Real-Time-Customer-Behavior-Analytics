#!/usr/bin/env python3
"""
Script kiểm tra dữ liệu trong MongoDB và Redis
"""

import redis
import pymongo
import json
from datetime import datetime
from pprint import pprint

# --- CẤU HÌNH KẾT NỐI ---
REDIS_HOST = "localhost"
REDIS_PORT = 6379

MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"

# ===== REDIS CHECK =====
print("\n" + "="*60)
print("📊 REDIS DATA CHECK")
print("="*60)

try:
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    r.ping()
    print("✅ Redis connected successfully!\n")
    
    # 1. Check session data
    print("--- 1. SESSION DATA (session:*) ---")
    session_keys = r.keys("session:*")
    print(f"Total sessions: {len(session_keys)}")
    
    if session_keys:
        for key in session_keys[:3]:  # Show first 3
            data = r.hgetall(key)
            print(f"\n{key}:")
            for k, v in data.items():
                print(f"  {k}: {v}")
    else:
        print("❌ No session data found")
    
    # 2. Check trending products
    print("\n--- 2. TRENDING PRODUCTS (trending_products) ---")
    trending = r.zrevrange("trending_products", 0, 9, withscores=True)
    if trending:
        for idx, (pid, score) in enumerate(trending):
            print(f"  {idx+1}. Product {pid}: {int(score)} views")
    else:
        print("❌ No trending products found")
    
    # 3. Check marketing counters
    print("\n--- 3. MARKETING COUNTERS ---")
    upsell_count = r.get("marketing_upsell_count") or 0
    abandon_count = r.get("marketing_abandonment_count") or 0
    push_count = r.get("marketing_push_count") or 0
    print(f"  Upsell Vouchers: {upsell_count}")
    print(f"  Cart Reminders: {abandon_count}")
    print(f"  Push Alerts: {push_count}")
    
    # 4. Check fraud alerts
    print("\n--- 4. FRAUD ALERTS (fraud_alerts_recent) ---")
    fraud_alerts = r.lrange("fraud_alerts_recent", 0, 4)
    fraud_count = r.get("fraud_alerts_count") or 0
    print(f"Total fraud alerts: {fraud_count}")
    if fraud_alerts:
        for idx, alert in enumerate(fraud_alerts):
            alert_obj = json.loads(alert)
            print(f"  {idx+1}. {alert_obj.get('fraud_type')} - User: {alert_obj.get('user_id')}")
    else:
        print("❌ No fraud alerts found")
    
    # 5. Check all keys pattern
    print("\n--- 5. ALL REDIS KEYS SUMMARY ---")
    all_keys = r.keys("*")
    print(f"Total keys in Redis: {len(all_keys)}")
    
    # Group by pattern
    patterns = {}
    for key in all_keys:
        prefix = key.split(":")[0] if ":" in key else key
        patterns[prefix] = patterns.get(prefix, 0) + 1
    
    print("Keys by pattern:")
    for pattern, count in sorted(patterns.items()):
        print(f"  {pattern}*: {count} keys")

except Exception as e:
    print(f"❌ Redis Error: {e}")

# ===== MONGODB CHECK =====
print("\n" + "="*60)
print("🗄️ MONGODB DATA CHECK")
print("="*60)

try:
    mongo_client = pymongo.MongoClient(MONGO_URI)
    db = mongo_client[DB_NAME]
    print("✅ MongoDB connected successfully!\n")
    
    # 1. Check collections
    print("--- 1. COLLECTIONS IN DATABASE ---")
    collections = db.list_collection_names()
    print(f"Collections found: {collections}\n")
    
    # 2. Check customers
    print("--- 2. CUSTOMERS COLLECTION ---")
    customers_count = db["customers"].count_documents({})
    print(f"Total customers: {customers_count}")
    if customers_count > 0:
        sample_customer = db["customers"].find_one()
        print(f"Sample customer:")
        print(f"  User ID: {sample_customer.get('user_id')}")
        print(f"  Email: {sample_customer.get('email')}")
        print(f"  Name: {sample_customer.get('profile', {}).get('name', 'N/A')}")
    
    # 3. Check products
    print("\n--- 3. PRODUCTS COLLECTION ---")
    products_count = db["products"].count_documents({})
    print(f"Total products: {products_count}")
    if products_count > 0:
        sample_product = db["products"].find_one()
        print(f"Sample product:")
        print(f"  Product ID: {sample_product.get('product_id')}")
        print(f"  Name: {sample_product.get('product_name')}")
        print(f"  Price: {sample_product.get('pricing', {}).get('discounted_price', 'N/A')}")
    
    # 4. Check events
    print("\n--- 4. EVENTS COLLECTION ---")
    events_count = db["events"].count_documents({})
    print(f"Total events: {events_count}")
    if events_count > 0:
        # Count by event type
        event_types = db["events"].aggregate([
            {"$group": {"_id": "$event_type", "count": {"$sum": 1}}}
        ])
        print("Events by type:")
        for et in event_types:
            print(f"  {et['_id']}: {et['count']}")
        
        # Show latest 3 events
        print(f"\nLatest 3 events:")
        latest_events = db["events"].find().sort("_id", -1).limit(3)
        for event in latest_events:
            print(f"  {event.get('event_type')} - User: {event.get('user_id')} - Product: {event.get('properties', {}).get('product_id', 'N/A')}")
    else:
        print("❌ No events found")
    
    # 5. Check fraud_alerts
    print("\n--- 5. FRAUD ALERTS COLLECTION ---")
    fraud_alerts_count = db["fraud_alerts"].count_documents({})
    print(f"Total fraud alerts: {fraud_alerts_count}")
    if fraud_alerts_count > 0:
        sample_alert = db["fraud_alerts"].find_one()
        print(f"Sample alert:")
        print(f"  Type: {sample_alert.get('fraud_type')}")
        print(f"  User: {sample_alert.get('user_id')}")
        print(f"  Risk Score: {sample_alert.get('risk_score')}")
    
    # 6. Check funnel_metrics
    print("\n--- 6. FUNNEL METRICS COLLECTION ---")
    funnel_count = db["funnel_metrics"].count_documents({})
    print(f"Total funnel records: {funnel_count}")
    if funnel_count > 0:
        latest_funnel = db["funnel_metrics"].find_one(sort=[("timestamp", -1)])
        print(f"Latest funnel record:")
        pprint(latest_funnel, depth=2)

except Exception as e:
    print(f"❌ MongoDB Error: {e}")

print("\n" + "="*60)
print("✅ Check complete!")
print("="*60)
