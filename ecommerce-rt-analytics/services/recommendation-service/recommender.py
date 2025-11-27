"""
Real-Time Recommendation Engine
=====================================
Hệ thống gợi ý sản phẩm theo thời gian thực cho:
1. Session-Based: Gợi ý trong phiên dựa trên sản phẩm xem hiện tại
2. User-Based: Gợi ý cá nhân hóa dựa trên lịch sử mua hàng
3. Frequently Bought Together (FBT): Sản phẩm thường mua kèm
4. Email Notifications: Gửi gợi ý qua email
"""

import os
import sys
import io

# Fix Unicode encoding for Windows console
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

import redis
import pymongo
import json
import time
import smtplib
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from collections import defaultdict
import logging

# --- CẤU HÌNH ---
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:adminpassword@mongodb:27017/")
DB_NAME = "ecommerce_db"

# === CẤU HÌNH TIỀN TỆ ===
RUPEE_TO_VND = 295.12  # Tỷ giá chuyển đổi

# Email Configuration
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
EMAIL_USER = os.getenv("EMAIL_USER", "your_email@gmail.com")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "your_password")
EMAIL_FROM = os.getenv("EMAIL_FROM", "noreply@ecommerce.com")

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("recommendation_engine.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# --- KẾT NỐI ---
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
mongo_client = pymongo.MongoClient(MONGO_URI)
mongo_db = mongo_client[DB_NAME]
products_col = mongo_db["products"]
customers_col = mongo_db["customers"]
recommendations_col = mongo_db["recommendations"]  # Lưu trữ recommendation records


class RecommendationEngine:
    """Engine chính cho recommendation"""
    
    def __init__(self):
        self.r = r
        self.products_col = products_col
        self.customers_col = customers_col
        self.recommendations_col = recommendations_col
        logger.info("🚀 Recommendation Engine initialized")
    
    # ============================================================
    # 1. FREQUENTLY BOUGHT TOGETHER (FBT)
    # ============================================================
    
    def track_purchase_pairs(self, user_id, purchased_products):
        """
        Theo dõi các cặp sản phẩm được mua cùng nhau
        Format: fbt:{product_id_1}:{product_id_2} = count
        """
        if len(purchased_products) < 2:
            return
        
        # Tạo sorted pairs để tránh duplicate (A-B = B-A)
        for i, pid1 in enumerate(purchased_products):
            for pid2 in purchased_products[i+1:]:
                # Luôn đặt id nhỏ trước
                if pid1 < pid2:
                    pair_key = f"fbt:{pid1}:{pid2}"
                else:
                    pair_key = f"fbt:{pid2}:{pid1}"
                
                self.r.hincrby("fbt_pairs", pair_key, 1)
                
                # Cũng track co-occurrence counts cho từng product
                self.r.zadd(f"fbt_candidates:{pid1}", {pid2: 1}, incr=True)
                self.r.zadd(f"fbt_candidates:{pid2}", {pid1: 1}, incr=True)
        
        logger.debug(f"✅ Tracked FBT pairs for user {user_id}: {len(purchased_products)} products")
    
    def get_fbt_recommendations(self, product_id, limit=3):
        """
        Lấy danh sách sản phẩm thường mua kèm với product_id
        """
        try:
            # Lấy top N sản phẩm được mua kèm
            fbt_products = self.r.zrevrange(f"fbt_candidates:{product_id}", 0, limit-1, withscores=True)
            
            recommendations = []
            for pid, score in fbt_products:
                product = self.products_col.find_one({"product_id": pid})
                if product:
                    recommendations.append({
                        "product_id": pid,
                        "name": product.get("product_name", "Unknown"),
                        "price": float(product.get("pricing", {}).get("actual_price", 0)),
                        "reason": f"Thường mua kèm (được chọn {int(score)} lần)",
                        "image_url": product.get("media", {}).get("img_link"),
                        "type": "fbt"
                    })
            
            return recommendations
        except Exception as e:
            logger.error(f"❌ FBT recommendation error for {product_id}: {e}")
            return []
    
    # ============================================================
    # 2. USER-BASED PERSONALIZED RECOMMENDATIONS
    # ============================================================
    
    def get_user_personalized_recommendations(self, user_id, limit=5):
        """
        Gợi ý cá nhân hóa dựa trên:
        - Lịch sử mua hàng
        - Danh mục yêu thích
        - Sản phẩm đã xem
        """
        try:
            customer = self.customers_col.find_one({"user_id": user_id})
            if not customer:
                logger.warning(f"⚠️ Customer not found: {user_id}")
                return []
            
            recommendations = []
            seen_products = set()
            
            # 1. Lấy danh mục yêu thích
            behavior_stats = customer.get("behavior_stats", {})
            fav_categories = behavior_stats.get("favorite_categories", [])
            purchase_history = customer.get("purchase_history", {}).get("product_ids", [])
            
            # 2. Thêm sản phẩm từ danh mục yêu thích
            if fav_categories:
                for cat in fav_categories[:3]:  # Top 3 categories
                    # Lấy ngẫu nhiên từ category, trừ đã mua
                    products = list(self.products_col.aggregate([
                        {"$match": {
                            "category": cat,
                            "product_id": {"$nin": purchase_history}
                        }},
                        {"$sample": {"size": 2}}
                    ]))
                    
                    for p in products:
                        pid = p["product_id"]
                        if pid not in seen_products and len(recommendations) < limit:
                            recommendations.append({
                                "product_id": pid,
                                "name": p.get("product_name", "Unknown"),
                                "price": float(p.get("pricing", {}).get("actual_price", 0)),
                                "reason": f"Từ danh mục yêu thích: {cat}",
                                "image_url": p.get("media", {}).get("img_link"),
                                "type": "personalized"
                            })
                            seen_products.add(pid)
            
            # 3. Nếu chưa đủ, thêm trending products
            if len(recommendations) < limit:
                trending = self.r.zrevrange("trending_products", 0, limit, withscores=True)
                for pid, score in trending:
                    if pid not in seen_products and pid not in purchase_history:
                        p = self.products_col.find_one({"product_id": pid})
                        if p and len(recommendations) < limit:
                            recommendations.append({
                                "product_id": pid,
                                "name": p.get("product_name", "Unknown"),
                                "price": float(p.get("pricing", {}).get("actual_price", 0)),
                                "reason": "🔥 Đang Hot - Bạn có thể thích",
                                "image_url": p.get("media", {}).get("img_link"),
                                "type": "trending"
                            })
                            seen_products.add(pid)
            
            logger.info(f"✅ Generated {len(recommendations)} personalized recommendations for {user_id}")
            return recommendations[:limit]
        
        except Exception as e:
            logger.error(f"❌ Personalized recommendation error for {user_id}: {e}")
            return []
    
    # ============================================================
    # 3. EMAIL NOTIFICATION
    # ============================================================
    
    def send_recommendation_email(self, user_id, recommendations, email_address=None):
        """
        Gửi email gợi ý sản phẩm cho người dùng
        """
        try:
            if not email_address:
                customer = self.customers_col.find_one({"user_id": user_id})
                if not customer:
                    logger.warning(f"⚠️ Customer not found: {user_id}")
                    return False
                email_address = customer.get("profile", {}).get("email")
            
            if not email_address:
                logger.warning(f"⚠️ No email address for user {user_id}")
                return False
            
            customer_name = self.customers_col.find_one({"user_id": user_id}).get("profile", {}).get("name", "Khách hàng")
            
            # Tạo email HTML
            html_content = self._build_email_html(customer_name, recommendations)
            
            # Gửi email
            msg = MIMEMultipart("alternative")
            msg["Subject"] = "🎁 Gợi ý Sản Phẩm Đặc Biệt Cho Bạn"
            msg["From"] = EMAIL_FROM
            msg["To"] = email_address
            
            msg.attach(MIMEText(html_content, "html"))
            
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
                server.starttls()
                server.login(EMAIL_USER, EMAIL_PASSWORD)
                server.send_message(msg)
            
            # Log email sent
            self.recommendations_col.insert_one({
                "user_id": user_id,
                "email": email_address,
                "recommendations": [r["product_id"] for r in recommendations],
                "type": "email",
                "timestamp": datetime.utcnow()
            })
            
            logger.info(f"✅ Email sent to {email_address} with {len(recommendations)} recommendations")
            return True
        
        except Exception as e:
            logger.error(f"❌ Email sending error for {user_id}: {e}")
            return False
    
    def _build_email_html(self, customer_name, recommendations):
        """Tạo HTML content cho email"""
        products_html = ""
        for rec in recommendations[:5]:  # Max 5 products in email
            products_html += f"""
            <tr style="border-bottom: 1px solid #ddd;">
                <td style="padding: 10px;">
                    <img src="{rec.get('image_url', 'https://via.placeholder.com/100')}" 
                         style="width: 80px; height: 80px; object-fit: contain;">
                </td>
                <td style="padding: 10px; vertical-align: middle;">
                    <h4 style="margin: 0; color: #333;">{rec['name']}</h4>
                    <p style="margin: 5px 0; color: #666; font-size: 12px;">{rec['reason']}</p>
                </td>
                <td style="padding: 10px; vertical-align: middle; text-align: right;">
                    <p style="margin: 0; color: #FF4B4B; font-weight: bold; font-size: 16px;">
                        {rec['price']:,.0f} VND
                    </p>
                </td>
            </tr>
            """
        
        html = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; background: #f9f9f9; padding: 20px; border-radius: 10px;">
                    <h2 style="color: #FF4B4B;">🎁 Gợi Ý Sản Phẩm Đặc Biệt</h2>
                    <p>Xin chào <strong>{customer_name}</strong>,</p>
                    <p>Chúng tôi đã lựa chọn những sản phẩm tuyệt vời dành riêng cho bạn:</p>
                    
                    <table style="width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden;">
                        {products_html}
                    </table>
                    
                    <p style="text-align: center; margin-top: 20px;">
                        <a href="http://ecommerce.local/shop" 
                           style="background: #FF4B4B; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; display: inline-block;">
                            🛒 Mua Ngay
                        </a>
                    </p>
                    
                    <hr style="border: none; border-top: 1px solid #ddd; margin: 20px 0;">
                    <p style="font-size: 12px; color: #999; text-align: center;">
                        Bạn nhận email này vì bạn là thành viên của chúng tôi.
                        <a href="http://ecommerce.local/unsubscribe" style="color: #FF4B4B;">Hủy đăng ký</a>
                    </p>
                </div>
            </body>
        </html>
        """
        return html
    
    # ============================================================
    # 4. BATCH RECOMMENDATION GENERATION
    # ============================================================
    
    def generate_daily_recommendations(self):
        """
        Chạy hàng ngày: Sinh recommendation cho tất cả active users
        """
        try:
            # Lấy danh sách users đã active trong 7 ngày
            active_users = self.customers_col.find({
                "metadata.last_active": {
                    "$gte": datetime.utcnow() - timedelta(days=7)
                }
            })
            
            sent_count = 0
            for user in active_users:
                user_id = user["user_id"]
                
                # Check user preference
                email_pref = user.get("preferences", {}).get("email_recommendations", True)
                if not email_pref:
                    continue
                
                # Generate recommendations
                recs = self.get_user_personalized_recommendations(user_id, limit=5)
                
                # Send email
                if recs:
                    email = user.get("profile", {}).get("email")
                    if self.send_recommendation_email(user_id, recs, email):
                        sent_count += 1
            
            logger.info(f"✅ Daily recommendation emails sent: {sent_count}")
            return sent_count
        
        except Exception as e:
            logger.error(f"❌ Daily recommendation generation error: {e}")
            return 0
    
    # ============================================================
    # 5. REAL-TIME ANALYTICS
    # ============================================================
    
    def track_recommendation_click(self, user_id, product_id, source_type):
        """
        Theo dõi khi user click vào recommendation
        source_type: 'fbt', 'personalized', 'trending', 'email'
        """
        try:
            self.r.hincrby(f"rec_click_by_type:{source_type}", product_id, 1)
            self.r.hincrby(f"rec_click_by_user:{user_id}", product_id, 1)
            
            # Track conversion (nếu user mua sản phẩm được recommend)
            self.recommendations_col.insert_one({
                "user_id": user_id,
                "product_id": product_id,
                "source": source_type,
                "event": "click",
                "timestamp": datetime.utcnow()
            })
            
            logger.debug(f"✅ Recommendation click tracked: {user_id} -> {product_id} ({source_type})")
        except Exception as e:
            logger.error(f"❌ Click tracking error: {e}")
    
    def track_recommendation_purchase(self, user_id, product_id, source_type):
        """
        Theo dõi khi user mua sản phẩm được recommend
        """
        try:
            self.r.hincrby(f"rec_conversion:{source_type}", product_id, 1)
            self.r.hincrby(f"rec_conversion_user:{user_id}", product_id, 1)
            
            # Increment conversion rate
            self.r.zadd("recommendation_ctr", {f"{source_type}:{product_id}": 1}, incr=True)
            
            self.recommendations_col.insert_one({
                "user_id": user_id,
                "product_id": product_id,
                "source": source_type,
                "event": "purchase",
                "timestamp": datetime.utcnow()
            })
            
            logger.info(f"✅ Recommendation conversion tracked: {user_id} -> {product_id} ({source_type})")
        except Exception as e:
            logger.error(f"❌ Conversion tracking error: {e}")
    
    def get_recommendation_analytics(self):
        """
        Lấy analytics về recommendation performance
        """
        try:
            analytics = {
                "total_recommendations_sent": int(self.recommendations_col.count_documents({"event": "click"})),
                "total_conversions": int(self.recommendations_col.count_documents({"event": "purchase"})),
                "by_type": {}
            }
            
            for rec_type in ["fbt", "personalized", "trending", "email"]:
                clicks = int(self.r.hlen(f"rec_click_by_type:{rec_type}") or 0)
                conversions = int(self.r.hlen(f"rec_conversion:{rec_type}") or 0)
                ctr = (conversions / clicks * 100) if clicks > 0 else 0
                
                analytics["by_type"][rec_type] = {
                    "clicks": clicks,
                    "conversions": conversions,
                    "ctr": f"{ctr:.2f}%"
                }
            
            return analytics
        except Exception as e:
            logger.error(f"❌ Analytics retrieval error: {e}")
            return {}


# ============================================================
# MAIN LOOP - Chạy background jobs
# ============================================================

def main():
    """Main loop cho recommendation engine"""
    engine = RecommendationEngine()
    
    logger.info("🚀 Recommendation Engine started")
    logger.info("Monitoring for: FBT tracking, personalized recommendations, email notifications")
    
    batch_counter = 0
    
    try:
        while True:
            try:
                batch_counter += 1
                
                # 1. Kiểm tra các purchase events mới
                purchase_key = "pending_purchases"
                if r.exists(purchase_key):
                    while True:
                        purchase_str = r.lpop(purchase_key)
                        if not purchase_str:
                            break
                        try:
                            purchase = json.loads(purchase_str)
                            user_id = purchase.get("user_id")
                            products = purchase.get("products", [])
                            
                            # Track FBT pairs
                            engine.track_purchase_pairs(user_id, products)
                        except json.JSONDecodeError:
                            pass
                
                # 2. Chạy batch recommendation mỗi 3600 batches (khoảng 1 giờ với 1s interval)
                if batch_counter % 3600 == 0:
                    logger.info("📧 Generating daily recommendations...")
                    engine.generate_daily_recommendations()
                
                # 3. Log analytics mỗi 600 batches (10 phút)
                if batch_counter % 600 == 0:
                    analytics = engine.get_recommendation_analytics()
                    logger.info(f"📊 Recommendation Analytics: {json.dumps(analytics, indent=2)}")
                
                time.sleep(1)
            
            except Exception as e:
                logger.error(f"❌ Main loop error: {e}")
                time.sleep(5)
    
    except KeyboardInterrupt:
        logger.info("🛑 Recommendation Engine stopped")


if __name__ == "__main__":
    main()
