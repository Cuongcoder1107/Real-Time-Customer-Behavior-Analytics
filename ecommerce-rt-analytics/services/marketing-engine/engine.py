import time
import os
import redis
import pymongo
import csv
import random
from datetime import datetime

# --- CẤU HÌNH ---
REDIS_HOST = "localhost"
REDIS_PORT = 6379
MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"
RETARGETING_FILE = "retargeting_list.csv"

# Ngưỡng thời gian
ABANDONMENT_THRESHOLD_SEC = 30

try:
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    mongo_client = pymongo.MongoClient(MONGO_URI)
    db = mongo_client[DB_NAME]
    print("✅ Marketing Engine Connected!")
    
    # Khởi tạo file CSV nếu chưa có
    if not os.path.exists(RETARGETING_FILE):
        with open(RETARGETING_FILE, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "user_id", "email", "segment", "reason"])
            
except Exception as e:
    print(f"❌ Lỗi kết nối: {e}")
    exit(1)

# --- HELPER FUNCTIONS ---

def get_customer_info(user_id):
    customer = db["customers"].find_one({"user_id": user_id})
    if not customer: return "Quý khách", "N/A"
    profile = customer.get("profile", {})
    return profile.get("name", "Quý khách"), profile.get("email", "N/A")

def get_product_name(product_id):
    product = db["products"].find_one({"product_id": product_id})
    return product.get("product_name", product_id) if product else product_id

def check_stock_status(product_id):
    """Giả lập check kho: Random trả về True nếu sắp hết hàng"""
    # Trong thực tế sẽ query DB kho vận
    return random.random() < 0.3 # 30% cơ hội là hàng sắp hết

def track_payment_failure(user_id, session_id, reason="failed_transaction"):
    """🚨 Fraud Detection: Track payment failures per user"""
    try:
        failures_key = f"payment_failures:{user_id}"
        timestamp = int(time.time() * 1000)
        r.hset(failures_key, timestamp, reason)
        r.expire(failures_key, 600)  # Keep for 10 minutes
        print(f"⚠️ [PAYMENT FAILURE] User {user_id}: {reason}")
    except Exception as e:
        print(f"❌ Error tracking payment failure: {e}")

# --- ACTION HANDLERS ---

def send_abandonment_alert(user_id, session_id):
    name, email = get_customer_info(user_id)
    print(f"""
    🛒 [CART REMINDER] EMAIL SENT!
    ---------------------------------------
    To: {name} ({email})
    Msg: "Bạn ơi, đừng bỏ quên món đồ trong giỏ hàng nhé!"
    ---------------------------------------
    """)
    # 📊 Ghi telemetry vào Redis để dashboard đọc
    timestamp = int(time.time() * 1000)
    r.incr("marketing_abandonment_count")
    r.setex(f"marketing_sent:abandon:{user_id}:{timestamp}", 86400, "1")

def send_upsell_offer(user_id, product_id, count):
    name, email = get_customer_info(user_id)
    prod_name = get_product_name(product_id)
    print(f"""
    🔥 [HIGH INTENT] UPSELL VOUCHER SENT!
    ---------------------------------------
    To: {name} ({email})
    Msg: "Bạn đã xem '{prod_name}' {count} lần. Tặng bạn mã GIAM10 để mua ngay!"
    ---------------------------------------
    """)
    # 📊 Ghi telemetry vào Redis để dashboard đọc
    timestamp = int(time.time() * 1000)
    r.incr("marketing_upsell_count")
    r.setex(f"marketing_sent:upsell:{user_id}:{timestamp}", 86400, "1")

def send_push_notification(user_id, product_id, reason):
    """Gửi thông báo đẩy qua App/Web"""
    name, _ = get_customer_info(user_id)
    prod_name = get_product_name(product_id)
    print(f"""
    📲 [PUSH NOTIFICATION] ALERT!
    ---------------------------------------
    User: {user_id} ({name})
    Content: "Nhanh tay lên! Sản phẩm '{prod_name}' {reason}!"
    ---------------------------------------
    """)
    # 📊 Ghi telemetry vào Redis để dashboard đọc
    timestamp = int(time.time() * 1000)
    r.incr("marketing_push_count")
    r.setex(f"marketing_sent:push:{user_id}:{timestamp}", 86400, "1")

def log_retargeting(user_id, segment, reason):
    """Ghi log user vào danh sách Retargeting (Google/FB Ads)"""
    _, email = get_customer_info(user_id)
    timestamp = datetime.now().isoformat()
    
    with open(RETARGETING_FILE, 'a', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([timestamp, user_id, email, segment, reason])
    
    print(f"📢 [RETARGETING] Added User {user_id} to segment '{segment}' (Reason: {reason})")

# --- MAIN LOOP ---

def run_engine():
    print("🚀 Marketing Engine đang chạy (Full Features)...")
    # 📊 Khởi tạo counters nếu chưa có
    if not r.exists("marketing_upsell_count"):
        r.set("marketing_upsell_count", 0)
    if not r.exists("marketing_abandonment_count"):
        r.set("marketing_abandonment_count", 0)
    if not r.exists("marketing_push_count"):
        r.set("marketing_push_count", 0)
    
    while True:
        try:
            current_ts = int(time.time() * 1000)
            
            for key in r.scan_iter("session:*"):
                session_id = key.split(":")[1]
                data = r.hgetall(key)
                
                user_id = data.get("user_id")
                cart_count = int(data.get("cart_count", 0))
                last_active = int(data.get("last_active", 0))
                has_purchase = int(data.get("has_purchase", 0))
                
                # 1. LOGIC BỎ GIỎ HÀNG (Cart Abandonment)
                time_diff_sec = (current_ts - last_active) / 1000
                if cart_count > 0 and has_purchase == 0 and time_diff_sec > ABANDONMENT_THRESHOLD_SEC:
                    alert_key = f"alert:abandon:{session_id}"
                    if not r.exists(alert_key):
                        send_abandonment_alert(user_id, session_id)
                        # Đồng thời thêm vào danh sách Retargeting
                        log_retargeting(user_id, "Cart_Abandoners", "Left items in cart > 30s")
                        r.setex(alert_key, 3600, "1")

                # 2. LOGIC HIGH INTENT (Revisit)
                revisit_key = f"revisit:{session_id}"
                revisit_map = r.hgetall(revisit_key)
                
                for pid, count in revisit_map.items():
                    count = int(count)
                    
                    # Upsell nếu xem nhiều (>1 lần) - Lowered threshold from 3 to 1 for testing
                    if count >= 2:
                        upsell_key = f"alert:upsell:{session_id}:{pid}"
                        if not r.exists(upsell_key):
                            send_upsell_offer(user_id, pid, count)
                            r.setex(upsell_key, 3600, "1")
                            
                    # 3. LOGIC PUSH NOTIFICATION (Low Stock / Price Drop)
                    # Nếu khách đang quan tâm (xem >= 1 lần) và SP sắp hết hàng
                    if count >= 1:
                        # Giả lập check tồn kho (30% xác suất)
                        if check_stock_status(pid):
                            push_key = f"alert:push_stock:{session_id}:{pid}"
                            if not r.exists(push_key):
                                send_push_notification(user_id, pid, "sắp hết hàng")
                                r.setex(push_key, 600, "1") # Không spam push trong 10p
                
                # 4. LOGIC PAYMENT FAILURE TRACKING (Fraud Detection)
                # Kiểm tra nếu thanh toán thất bại
                payment_attempts = int(data.get("payment_attempt_count", 0))
                has_purchase = int(data.get("has_purchase", 0))
                
                # Nếu có payment_attempt nhưng không có purchase => failed
                if payment_attempts > 0 and has_purchase == 0:
                    # Simulate: 30% payment attempts thất bại
                    if random.random() < 0.3:
                        track_payment_failure(user_id, session_id, f"payment_attempt_failed")
                
                # 5. EMAIL TRIGGER (Real-Time Recommendation)
                # Trigger personalized recommendation email for high-intent users
                revisit_count = len(r.hgetall(f"revisit:{session_id}") or {})
                if revisit_count >= 3 and has_purchase == 0:
                    # Queue email for personalized recommendations
                    import json
                    email_task = {
                        "type": "personalized_recommendations",
                        "user_id": user_id,
                        "timestamp": int(time.time())
                    }
                    r.rpush("pending_emails", json.dumps(email_task))
                    print(f"📧 Personalized recommendation email queued for {user_id}")

            time.sleep(2)
            
        except Exception as e:
            print(f"⚠️ Lỗi Engine: {e}")
            time.sleep(5)

if __name__ == "__main__":
    run_engine()
