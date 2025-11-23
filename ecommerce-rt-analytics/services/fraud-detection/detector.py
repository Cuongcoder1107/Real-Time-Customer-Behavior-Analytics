import time
import os
import redis
import pymongo
import csv
import json
from datetime import datetime, timedelta
from collections import defaultdict
import statistics

# --- CẤU HÌNH ---
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:adminpassword@localhost:27017/")
DB_NAME = "ecommerce_db"
FRAUD_LOG_FILE = "fraud_alerts.csv"

# Thresholds cho fraud detection
PAYMENT_FAILURE_THRESHOLD = 3  # 3 lần thất bại
PAYMENT_FAILURE_WINDOW = 600  # 10 phút
RAPID_CLICK_THRESHOLD = 10  # 10 events
RAPID_CLICK_WINDOW = 5  # 5 giây (5000ms)
CART_ADD_REMOVE_RATIO = 0.8  # 80% remove = suspicious
MIN_SESSION_DURATION = 1  # 1 giây (too fast = bot?)

try:
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    mongo_client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    mongo_client.server_info()
    db = mongo_client[DB_NAME]
    print("✅ Fraud Detection Engine Connected!")
    
    # Khởi tạo file CSV nếu chưa có
    if not os.path.exists(FRAUD_LOG_FILE):
        with open(FRAUD_LOG_FILE, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "user_id", "session_id", "risk_score", "fraud_type", "details", "action"])
            
except Exception as e:
    print(f"❌ Lỗi kết nối: {e}")
    exit(1)

# --- HELPER FUNCTIONS ---

def get_customer_info(user_id):
    """Lấy thông tin khách từ MongoDB"""
    try:
        customer = db["customers"].find_one({"user_id": user_id})
        if not customer:
            return "Unknown", "N/A", "N/A"
        profile = customer.get("profile", {})
        email = profile.get("email", "N/A")
        phone = profile.get("phone", "N/A")
        return profile.get("name", "Unknown"), email, phone
    except:
        return "Unknown", "N/A", "N/A"

def log_fraud_alert(user_id, session_id, risk_score, fraud_type, details, action="flag_for_review"):
    """Ghi log fraud alert vào CSV"""
    try:
        name, email, phone = get_customer_info(user_id)
        timestamp = datetime.now().isoformat()
        
        with open(FRAUD_LOG_FILE, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                timestamp, 
                user_id, 
                session_id, 
                f"{risk_score:.2f}",
                fraud_type, 
                json.dumps(details),
                action
            ])
        
        print(f"""
        ⚠️ [FRAUD ALERT] {fraud_type.upper()}
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        User: {name} ({email})
        Session: {session_id}
        Risk Score: {risk_score:.2f}/100
        Type: {fraud_type}
        Details: {json.dumps(details, ensure_ascii=False)}
        Action: {action}
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        """)
        
        # Lưu vào Redis để dashboard đọc
        r.incr("fraud_alerts_count")
        r.lpush("fraud_alerts_recent", json.dumps({
            "timestamp": timestamp,
            "user_id": user_id,
            "session_id": session_id,
            "risk_score": risk_score,
            "fraud_type": fraud_type,
            "name": name
        }))
        r.ltrim("fraud_alerts_recent", 0, 99)  # Keep last 100
        
    except Exception as e:
        print(f"❌ Error logging fraud alert: {e}")

# --- DETECTION FUNCTIONS ---

def detect_multiple_payment_failures(user_id, session_id, current_ts):
    """
    Phát hiện: Nhiều lần thanh toán thất bại
    Điều kiện: >= 3 lần thất bại trong 10 phút
    """
    try:
        failures_key = f"payment_failures:{user_id}"
        
        # Lấy tất cả failures trong cửa sổ thời gian
        failures = r.hgetall(failures_key)
        
        if not failures:
            return None
        
        # Lọc failures trong cửa sổ (10 phút)
        window_start = current_ts - (PAYMENT_FAILURE_WINDOW * 1000)
        recent_failures = []
        
        for timestamp_str, reason in failures.items():
            try:
                ts = int(timestamp_str)
                if ts > window_start:
                    recent_failures.append((ts, reason))
            except:
                pass
        
        if len(recent_failures) >= PAYMENT_FAILURE_THRESHOLD:
            risk_score = min(100, 30 + (len(recent_failures) - 3) * 15)
            details = {
                "failure_count": len(recent_failures),
                "threshold": PAYMENT_FAILURE_THRESHOLD,
                "window_minutes": PAYMENT_FAILURE_WINDOW // 60,
                "reasons": [reason for _, reason in recent_failures[-3:]]
            }
            
            log_fraud_alert(
                user_id, session_id, risk_score,
                "MULTIPLE_PAYMENT_FAILURES",
                details,
                "block_transaction"
            )
            
            return {
                "type": "multiple_payment_failures",
                "risk_score": risk_score,
                "details": details
            }
        
        return None
        
    except Exception as e:
        print(f"⚠️ Error in payment failure detection: {e}")
        return None

def detect_rapid_clicking(user_id, session_id, current_ts):
    """
    Phát hiện: Click quá nhanh (likely bot)
    Điều kiện: >= 10 events trong 5 giây
    """
    try:
        events_key = f"session_events:{session_id}"
        
        # Lấy tất cả events của session
        events = r.lrange(events_key, 0, -1)
        
        if len(events) < RAPID_CLICK_THRESHOLD:
            return None
        
        # Parse timestamps từ events
        timestamps = []
        for event_str in events[-RAPID_CLICK_THRESHOLD:]:  # Check last 10 events
            try:
                event = json.loads(event_str)
                timestamps.append(int(event.get("ts", 0)))
            except:
                pass
        
        if len(timestamps) < RAPID_CLICK_THRESHOLD:
            return None
        
        # Kiểm tra nếu 10 events xảy ra trong 5 giây
        time_range = timestamps[-1] - timestamps[0]
        
        if time_range < (RAPID_CLICK_WINDOW * 1000):  # 5 seconds in ms
            risk_score = min(100, 40 + (10 - time_range / 500))  # Higher score if faster
            details = {
                "events_count": len(timestamps),
                "time_range_ms": time_range,
                "threshold_ms": RAPID_CLICK_WINDOW * 1000,
                "events_per_second": len(timestamps) / (time_range / 1000 + 0.1)
            }
            
            log_fraud_alert(
                user_id, session_id, risk_score,
                "RAPID_CLICKING_PATTERN",
                details,
                "flag_for_review"
            )
            
            return {
                "type": "rapid_clicking",
                "risk_score": risk_score,
                "details": details
            }
        
        return None
        
    except Exception as e:
        print(f"⚠️ Error in rapid clicking detection: {e}")
        return None

def detect_suspicious_cart_behavior(user_id, session_id, current_ts):
    """
    Phát hiện: Hành vi giỏ hàng bất thường
    Điều kiện: 
    - Add/Remove ratio cao (80% remove)
    - Rapid add/remove pattern (add nhiều lần rồi remove hết)
    """
    try:
        session_key = f"session:{session_id}"
        data = r.hgetall(session_key)
        
        if not data:
            return None
        
        # Lấy cart behavior từ event logs
        cart_adds = r.hget(session_key, "cart_add_count") or 0
        cart_removes = r.hget(session_key, "cart_remove_count") or 0
        
        try:
            cart_adds = int(cart_adds)
            cart_removes = int(cart_removes)
        except:
            return None
        
        if cart_adds == 0:
            return None
        
        remove_ratio = cart_removes / (cart_adds + cart_removes)
        
        # Kiểm tra nếu remove ratio quá cao (suspicious)
        if remove_ratio > CART_ADD_REMOVE_RATIO and cart_adds >= 3:
            risk_score = min(100, 35 + (remove_ratio - CART_ADD_REMOVE_RATIO) * 100)
            details = {
                "cart_adds": cart_adds,
                "cart_removes": cart_removes,
                "remove_ratio": f"{remove_ratio:.2%}",
                "threshold_ratio": f"{CART_ADD_REMOVE_RATIO:.2%}"
            }
            
            log_fraud_alert(
                user_id, session_id, risk_score,
                "SUSPICIOUS_CART_BEHAVIOR",
                details,
                "monitor"
            )
            
            return {
                "type": "suspicious_cart_behavior",
                "risk_score": risk_score,
                "details": details
            }
        
        return None
        
    except Exception as e:
        print(f"⚠️ Error in cart behavior detection: {e}")
        return None

def detect_abnormal_session_duration(user_id, session_id, current_ts):
    """
    Phát hiện: Session duration bất thường
    Điều kiện:
    - Rất ngắn (< 1s) nhưng có purchase = bot
    - Rất dài (> 4 giờ) mà nhiều purchases = reseller/bot
    """
    try:
        session_key = f"session:{session_id}"
        data = r.hgetall(session_key)
        
        if not data:
            return None
        
        start_time = int(data.get("start_time", 0))
        last_active = int(data.get("last_active", 0))
        has_purchase = int(data.get("has_purchase", 0))
        total_views = int(data.get("total_views", 0))
        
        session_duration = (last_active - start_time) / 1000.0  # seconds
        
        # Kiểm tra 1: Rất ngắn nhưng mua
        if session_duration < MIN_SESSION_DURATION and has_purchase == 1:
            risk_score = 60  # Medium risk
            details = {
                "session_duration_seconds": f"{session_duration:.2f}",
                "threshold_seconds": MIN_SESSION_DURATION,
                "has_purchase": has_purchase,
                "total_views": total_views
            }
            
            log_fraud_alert(
                user_id, session_id, risk_score,
                "ABNORMAL_SESSION_DURATION",
                details,
                "flag_for_review"
            )
            
            return {
                "type": "abnormal_session_duration",
                "risk_score": risk_score,
                "details": details
            }
        
        return None
        
    except Exception as e:
        print(f"⚠️ Error in session duration detection: {e}")
        return None

def detect_high_value_transaction_anomaly(user_id, session_id, current_ts):
    """
    Phát hiện: Giao dịch cao bất thường
    Điều kiện:
    - Nhiều sản phẩm cao giá trong 1 session
    - Từ new user
    - Khác biệt lớn so với average user
    """
    try:
        # Lấy thông tin user
        customer = db["customers"].find_one({"user_id": user_id})
        if not customer:
            return None
        
        behavior_stats = customer.get("behavior_stats", {})
        lifetime_value = float(behavior_stats.get("lifetime_value", 0))
        
        # Lấy session data
        session_key = f"session:{session_id}"
        data = r.hgetall(session_key)
        
        if not data:
            return None
        
        cart_count = int(data.get("cart_count", 0))
        total_views = int(data.get("total_views", 0))
        
        # Nếu user mới (lifetime_value < 100k) nhưng add > 5 items = suspicious
        if lifetime_value < 100000 and cart_count >= 5 and total_views < 10:
            risk_score = min(100, 45 + (cart_count - 5) * 5)
            details = {
                "lifetime_value": lifetime_value,
                "cart_count": cart_count,
                "total_views": total_views,
                "suspicious_pattern": "new_user_high_cart_low_views"
            }
            
            log_fraud_alert(
                user_id, session_id, risk_score,
                "HIGH_VALUE_ANOMALY",
                details,
                "flag_for_review"
            )
            
            return {
                "type": "high_value_anomaly",
                "risk_score": risk_score,
                "details": details
            }
        
        return None
        
    except Exception as e:
        print(f"⚠️ Error in high value transaction detection: {e}")
        return None

def calculate_session_risk_score(user_id, session_id, current_ts):
    """
    Tính tổng risk score từ tất cả detections
    """
    try:
        detections = []
        max_risk = 0
        total_risk = 0
        
        # Chạy tất cả detections
        det1 = detect_multiple_payment_failures(user_id, session_id, current_ts)
        if det1:
            detections.append(det1)
            max_risk = max(max_risk, det1["risk_score"])
            total_risk += det1["risk_score"]
        
        det2 = detect_rapid_clicking(user_id, session_id, current_ts)
        if det2:
            detections.append(det2)
            max_risk = max(max_risk, det2["risk_score"])
            total_risk += det2["risk_score"]
        
        det3 = detect_suspicious_cart_behavior(user_id, session_id, current_ts)
        if det3:
            detections.append(det3)
            max_risk = max(max_risk, det3["risk_score"])
            total_risk += det3["risk_score"]
        
        det4 = detect_abnormal_session_duration(user_id, session_id, current_ts)
        if det4:
            detections.append(det4)
            max_risk = max(max_risk, det4["risk_score"])
            total_risk += det4["risk_score"]
        
        det5 = detect_high_value_transaction_anomaly(user_id, session_id, current_ts)
        if det5:
            detections.append(det5)
            max_risk = max(max_risk, det5["risk_score"])
            total_risk += det5["risk_score"]
        
        if detections:
            # Avg score với weight trên max
            avg_risk = (total_risk + max_risk * 2) / (len(detections) + 2)
            return min(100, avg_risk), detections
        
        return 0, []
        
    except Exception as e:
        print(f"❌ Error calculating risk score: {e}")
        return 0, []

# --- MAIN LOOP ---

def run_detector():
    print("🚀 Fraud Detection Engine đang chạy...")
    
    # Khởi tạo counter
    if not r.exists("fraud_alerts_count"):
        r.set("fraud_alerts_count", 0)
    
    detection_count = 0
    
    while True:
        try:
            current_ts = int(time.time() * 1000)
            
            # Scan tất cả active sessions
            for key in r.scan_iter("session:*"):
                session_id = key.split(":")[1]
                data = r.hgetall(key)
                
                user_id = data.get("user_id")
                has_purchase = int(data.get("has_purchase", 0))
                
                # Chỉ check fraud nếu có purchase hoặc payment attempt
                if has_purchase == 1:
                    risk_score, detections = calculate_session_risk_score(
                        user_id, session_id, current_ts
                    )
                    
                    # Lưu risk score vào session
                    if risk_score > 0:
                        r.hset(key, "fraud_risk_score", f"{risk_score:.2f}")
                        detection_count += 1
                        
                        # Nếu high risk (> 70), block transaction
                        if risk_score >= 70:
                            r.hset(key, "fraud_status", "BLOCKED")
                            print(f"🚨 TRANSACTION BLOCKED for {user_id} (Risk: {risk_score:.0f})")
                        elif risk_score >= 50:
                            r.hset(key, "fraud_status", "MANUAL_REVIEW")
                            print(f"⚠️ MANUAL REVIEW needed for {user_id} (Risk: {risk_score:.0f})")
                        else:
                            r.hset(key, "fraud_status", "MONITORING")
            
            print(f"✅ Fraud detection cycle completed. Detected: {detection_count}")
            detection_count = 0
            time.sleep(5)
            
        except Exception as e:
            print(f"⚠️ Lỗi Detector: {e}")
            time.sleep(10)

if __name__ == "__main__":
    run_detector()
