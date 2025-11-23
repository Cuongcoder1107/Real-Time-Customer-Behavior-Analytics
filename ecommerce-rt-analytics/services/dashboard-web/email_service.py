"""
Email Notification Service
=====================================
Dịch vụ gửi email gợi ý sản phẩm theo thời gian thực
"""

import os
import redis
import pymongo
import smtplib
import json
import time
import logging
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

# --- CẤU HÌNH ---
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:adminpassword@mongodb:27017/")
DB_NAME = "ecommerce_db"

# Email Configuration
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
EMAIL_USER = os.getenv("EMAIL_USER", "your_email@gmail.com")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "your_password")
EMAIL_FROM = os.getenv("EMAIL_FROM", "noreply@ecommerce.com")
ECOMMERCE_URL = os.getenv("ECOMMERCE_URL", "http://ecommerce.local")

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("email_service.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# --- KẾT NỐI ---
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
mongo_client = pymongo.MongoClient(MONGO_URI)
mongo_db = mongo_client[DB_NAME]
customers_col = mongo_db["customers"]
products_col = mongo_db["products"]
email_logs_col = mongo_db["email_logs"]


class EmailService:
    """Service gửi email"""
    
    def __init__(self):
        self.r = r
        self.customers_col = customers_col
        self.products_col = products_col
        self.email_logs_col = email_logs_col
        logger.info("🚀 Email Service initialized")
    
    def send_email(self, to_email, subject, html_content):
        """
        Gửi email HTML
        """
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = EMAIL_FROM
            msg["To"] = to_email
            
            msg.attach(MIMEText(html_content, "html"))
            
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
                server.starttls()
                server.login(EMAIL_USER, EMAIL_PASSWORD)
                server.send_message(msg)
            
            logger.info(f"✅ Email sent to {to_email}")
            return True
        except Exception as e:
            logger.error(f"❌ Failed to send email to {to_email}: {e}")
            return False
    
    def build_recommendation_email(self, customer_name, recommendations):
        """
        Xây dựng HTML cho email gợi ý
        """
        products_html = ""
        for rec in recommendations[:5]:
            products_html += f"""
            <tr style="border-bottom: 1px solid #eee;">
                <td style="padding: 15px; text-align: center;">
                    <img src="{rec.get('image_url', 'https://via.placeholder.com/100')}" 
                         style="width: 80px; height: 80px; object-fit: contain; border-radius: 5px;">
                </td>
                <td style="padding: 15px; vertical-align: middle;">
                    <h4 style="margin: 0 0 5px 0; color: #333; font-size: 14px;">{rec['name']}</h4>
                    <p style="margin: 0; color: #666; font-size: 12px;">{rec['reason']}</p>
                </td>
                <td style="padding: 15px; vertical-align: middle; text-align: right; white-space: nowrap;">
                    <p style="margin: 0; color: #FF4B4B; font-weight: bold; font-size: 16px;">
                        {rec['price']:,.0f}đ
                    </p>
                </td>
            </tr>
            """
        
        html = f"""
        <html>
            <body style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: #333; background: #f5f5f5;">
                <div style="max-width: 650px; margin: 0 auto; background: white; border-radius: 10px; overflow: hidden; box-shadow: 0 2px 10px rgba(0,0,0,0.1);">
                    
                    <!-- Header -->
                    <div style="background: linear-gradient(135deg, #FF4B4B, #FF6B6B); padding: 30px 20px; text-align: center; color: white;">
                        <h1 style="margin: 0; font-size: 28px;">🎁 Gợi Ý Sản Phẩm Đặc Biệt</h1>
                        <p style="margin: 10px 0 0 0; font-size: 14px; opacity: 0.9;">Dành riêng cho bạn</p>
                    </div>
                    
                    <!-- Content -->
                    <div style="padding: 30px 20px;">
                        <p style="font-size: 16px; margin: 0 0 20px 0;">
                            Xin chào <strong>{customer_name}</strong>,
                        </p>
                        <p style="font-size: 14px; color: #666; margin: 0 0 25px 0;">
                            Dựa trên lịch sử mua hàng và sở thích của bạn, chúng tôi đã tuyển chọn những sản phẩm tuyệt vời mà bạn có thể yêu thích:
                        </p>
                        
                        <!-- Products Table -->
                        <table style="width: 100%; border-collapse: collapse; margin-bottom: 25px;">
                            {products_html}
                        </table>
                        
                        <!-- CTA Button -->
                        <div style="text-align: center; margin-bottom: 25px;">
                            <a href="{ECOMMERCE_URL}/shop" 
                               style="background: linear-gradient(135deg, #FF4B4B, #FF6B6B); color: white; padding: 14px 40px; text-decoration: none; border-radius: 6px; display: inline-block; font-weight: bold; font-size: 16px; transition: all 0.3s;">
                                🛒 Mua Ngay
                            </a>
                        </div>
                        
                        <!-- Benefits -->
                        <div style="background: #f9f9f9; padding: 15px; border-radius: 6px; margin-bottom: 20px;">
                            <p style="margin: 0; font-size: 13px; color: #666;">
                                ✓ Miễn phí vận chuyển cho đơn từ 500k<br>
                                ✓ Hoàn tiền 100% nếu không hài lòng<br>
                                ✓ Khách hàng VIP được ưu đãi đặc biệt
                            </p>
                        </div>
                    </div>
                    
                    <!-- Footer -->
                    <div style="background: #f5f5f5; padding: 20px; text-align: center; border-top: 1px solid #eee;">
                        <p style="margin: 0; font-size: 12px; color: #999;">
                            © 2025 E-Commerce Store. All rights reserved.
                        </p>
                        <p style="margin: 10px 0 0 0; font-size: 11px; color: #bbb;">
                            <a href="{ECOMMERCE_URL}/unsubscribe?user={customer_name}" style="color: #FF4B4B; text-decoration: none;">
                                Hủy đăng ký
                            </a>
                            | 
                            <a href="{ECOMMERCE_URL}/preferences" style="color: #FF4B4B; text-decoration: none;">
                                Cài đặt Email
                            </a>
                        </p>
                    </div>
                </div>
            </body>
        </html>
        """
        return html
    
    def build_abandoned_cart_email(self, customer_name, cart_items):
        """
        Email cho người dùng bỏ giỏ hàng
        """
        products_html = ""
        total_price = 0
        
        for item in cart_items[:5]:
            price = float(item.get('price', 0))
            total_price += price
            products_html += f"""
            <tr style="border-bottom: 1px solid #eee;">
                <td style="padding: 10px; text-align: center;">
                    <img src="{item.get('image_url', 'https://via.placeholder.com/80')}" 
                         style="width: 60px; height: 60px; object-fit: contain;">
                </td>
                <td style="padding: 10px; vertical-align: middle;">
                    <p style="margin: 0; color: #333; font-size: 13px; font-weight: bold;">{item['name']}</p>
                    <p style="margin: 0; color: #666; font-size: 11px;">x{item.get('quantity', 1)}</p>
                </td>
                <td style="padding: 10px; vertical-align: middle; text-align: right;">
                    <p style="margin: 0; color: #FF4B4B; font-weight: bold;">{price:,.0f}đ</p>
                </td>
            </tr>
            """
        
        html = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px; border: 1px solid #ddd;">
                    
                    <h2 style="color: #FF4B4B; margin-top: 0;">⚠️ Bạn Quên Giỏ Hàng!</h2>
                    <p>Xin chào {customer_name},</p>
                    <p>Chúng tôi nhận thấy bạn đã thêm những sản phẩm vào giỏ nhưng chưa thanh toán:</p>
                    
                    <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
                        {products_html}
                    </table>
                    
                    <p style="background: #fff3cd; padding: 10px; border-radius: 5px; border-left: 4px solid #ffc107;">
                        <strong>Tổng cộng:</strong> {total_price:,.0f}đ
                    </p>
                    
                    <div style="text-align: center; margin: 20px 0;">
                        <a href="{ECOMMERCE_URL}/cart" 
                           style="background: #FF4B4B; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; display: inline-block; font-weight: bold;">
                            ✓ Hoàn Thành Thanh Toán
                        </a>
                    </div>
                    
                    <p style="color: #666; font-size: 13px;">
                        <strong>💡 Gợi ý:</strong> Sử dụng mã <strong style="color: #FF4B4B;">COMEBACK10</strong> để nhận giảm 10% trên đơn hàng này!
                    </p>
                </div>
            </body>
        </html>
        """
        return html
    
    def build_fbt_email(self, customer_name, purchased_product, fbt_products):
        """
        Email "Frequently Bought Together" - sản phẩm thường mua kèm
        """
        fbt_html = ""
        for item in fbt_products[:3]:
            fbt_html += f"""
            <div style="display: inline-block; width: 30%; margin: 5px; text-align: center; vertical-align: top;">
                <img src="{item.get('image_url', 'https://via.placeholder.com/100')}" 
                     style="width: 100%; height: 120px; object-fit: contain; border-radius: 5px;">
                <p style="margin: 8px 0 0 0; font-size: 12px; font-weight: bold;">{item['name']}</p>
                <p style="margin: 5px 0; color: #FF4B4B; font-weight: bold;">{item['price']:,.0f}đ</p>
            </div>
            """
        
        html = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; background: white; padding: 20px; border-radius: 10px;">
                    
                    <h2 style="color: #FF4B4B;">📦 Sản Phẩm Thường Mua Kèm</h2>
                    <p>Xin chào {customer_name},</p>
                    <p>Vì bạn vừa mua <strong>{purchased_product['name']}</strong>, chúng tôi gợi ý những sản phẩm được mua kèm:</p>
                    
                    <div style="text-align: center; margin: 20px 0; background: #f9f9f9; padding: 20px; border-radius: 5px;">
                        {fbt_html}
                    </div>
                    
                    <div style="text-align: center; margin: 20px 0;">
                        <a href="{ECOMMERCE_URL}/shop" 
                           style="background: #FF4B4B; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; display: inline-block; font-weight: bold;">
                            ✓ Mua Kèm Ngay
                        </a>
                    </div>
                </div>
            </body>
        </html>
        """
        return html
    
    def send_personalized_recommendations(self, user_id):
        """
        Gửi gợi ý cá nhân hóa cho user
        """
        try:
            customer = self.customers_col.find_one({"user_id": user_id})
            if not customer:
                logger.warning(f"⚠️ Customer not found: {user_id}")
                return False
            
            # Check email preference
            email_pref = customer.get("preferences", {}).get("email_recommendations", True)
            if not email_pref:
                logger.info(f"⏭️ Email disabled for user {user_id}")
                return False
            
            email = customer.get("profile", {}).get("email")
            if not email:
                logger.warning(f"⚠️ No email for user {user_id}")
                return False
            
            name = customer.get("profile", {}).get("name", "Khách hàng")
            
            # Get recommendations từ Redis
            # (hoặc gọi từ recommendation engine)
            recommendations = [
                {
                    "name": "Product A",
                    "price": 299000,
                    "reason": "Từ danh mục yêu thích",
                    "image_url": "https://via.placeholder.com/100"
                },
                {
                    "name": "Product B",
                    "price": 199000,
                    "reason": "Các bạn cũng thích",
                    "image_url": "https://via.placeholder.com/100"
                }
            ]
            
            html = self.build_recommendation_email(name, recommendations)
            
            if self.send_email(email, "🎁 Gợi ý Sản Phẩm Đặc Biệt Cho Bạn", html):
                # Log email sent
                self.email_logs_col.insert_one({
                    "user_id": user_id,
                    "email": email,
                    "type": "personalized_recommendations",
                    "timestamp": datetime.utcnow(),
                    "status": "sent"
                })
                return True
            return False
        
        except Exception as e:
            logger.error(f"❌ Personalized recommendation email error: {e}")
            return False
    
    def send_abandoned_cart_notification(self, user_id):
        """
        Gửi email cart abandonment
        """
        try:
            customer = self.customers_col.find_one({"user_id": user_id})
            if not customer:
                return False
            
            # Get cart items from Redis
            cart_items = self.r.smembers(f"cart:{user_id}")
            if not cart_items:
                return False
            
            email = customer.get("profile", {}).get("email")
            name = customer.get("profile", {}).get("name", "Khách hàng")
            
            # Fetch product details
            cart_details = []
            for pid in list(cart_items)[:5]:
                product = self.products_col.find_one({"product_id": pid})
                if product:
                    cart_details.append({
                        "name": product.get("product_name"),
                        "price": float(product.get("pricing", {}).get("actual_price", 0)),
                        "image_url": product.get("media", {}).get("img_link"),
                        "quantity": 1
                    })
            
            if not cart_details:
                return False
            
            html = self.build_abandoned_cart_email(name, cart_details)
            
            if self.send_email(email, "⚠️ Bạn Quên Giỏ Hàng!", html):
                self.email_logs_col.insert_one({
                    "user_id": user_id,
                    "email": email,
                    "type": "abandoned_cart",
                    "timestamp": datetime.utcnow(),
                    "status": "sent"
                })
                # Update flag in Redis
                self.r.setex(f"cart_reminder_sent:{user_id}", 86400, "1")  # 24 hour cooldown
                return True
            
            return False
        
        except Exception as e:
            logger.error(f"❌ Abandoned cart email error: {e}")
            return False


def main():
    """Main loop cho email service"""
    service = EmailService()
    
    logger.info("🚀 Email Service started")
    
    try:
        while True:
            try:
                # Check for pending email tasks
                pending_email = r.lpop("pending_emails")
                
                if pending_email:
                    try:
                        task = json.loads(pending_email)
                        task_type = task.get("type")
                        user_id = task.get("user_id")
                        
                        if task_type == "personalized_recommendations":
                            service.send_personalized_recommendations(user_id)
                        elif task_type == "abandoned_cart":
                            service.send_abandoned_cart_notification(user_id)
                        elif task_type == "fbt":
                            # Handle FBT emails
                            pass
                    
                    except json.JSONDecodeError:
                        pass
                
                time.sleep(1)
            
            except Exception as e:
                logger.error(f"❌ Main loop error: {e}")
                time.sleep(5)
    
    except KeyboardInterrupt:
        logger.info("🛑 Email Service stopped")


if __name__ == "__main__":
    main()
