"""
Discount Code & Voucher Management System
=====================================
Quản lý tạo, phân phối, theo dõi mã giảm giá
"""

import os
import redis
import pymongo
import random
import string
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# --- KẾT NỐI ---
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:adminpassword@mongodb:27017/")

r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
mongo_client = pymongo.MongoClient(MONGO_URI)
mongo_db = mongo_client["ecommerce_db"]


class DiscountCodeManager:
    """Quản lý mã giảm giá"""
    
    def __init__(self):
        self.r = r
        self.collection = mongo_db["discount_codes"]
        self.redemption_collection = mongo_db["redemptions"]
        logger.info("🚀 Discount Code Manager initialized")
    
    def generate_code(self, length: int = 8) -> str:
        """Tạo mã giảm giá ngẫu nhiên"""
        characters = string.ascii_uppercase + string.digits
        code = ''.join(random.choice(characters) for _ in range(length))
        return code
    
    def create_campaign(self, campaign: Dict) -> bool:
        """
        Tạo chiến dịch mã giảm giá
        
        campaign = {
            "campaign_name": "Black Friday Sale",
            "discount_percent": 30,
            "discount_amount": None,  # Either percent OR amount
            "max_uses": 1000,
            "uses_per_user": 1,
            "valid_from": "2025-01-20",
            "valid_until": "2025-01-22",
            "segments": ["active", "at_risk"],
            "min_cart_value": 500000,
            "applicable_categories": ["electronics", "home"],
            "rule_id": "rule_001",  # Link to marketing rule
            "description": "30% off Black Friday"
        }
        """
        try:
            campaign_id = f"camp_{datetime.now().strftime('%Y%m%d%H%M%S')}"
            
            # Tạo danh sách mã
            num_codes = campaign.get("max_uses", 100)
            codes = []
            
            for _ in range(num_codes):
                code = self.generate_code(10)
                
                # Đảm bảo code unique
                while self.collection.find_one({"code": code}):
                    code = self.generate_code(10)
                
                codes.append(code)
            
            # Lưu campaign
            campaign_doc = {
                "campaign_id": campaign_id,
                "campaign_name": campaign.get("campaign_name"),
                "discount_percent": campaign.get("discount_percent"),
                "discount_amount": campaign.get("discount_amount"),
                "codes": codes,
                "total_codes": len(codes),
                "max_uses": campaign.get("max_uses"),
                "uses_per_user": campaign.get("uses_per_user", 1),
                "valid_from": campaign.get("valid_from"),
                "valid_until": campaign.get("valid_until"),
                "segments": campaign.get("segments", []),
                "min_cart_value": campaign.get("min_cart_value", 0),
                "applicable_categories": campaign.get("applicable_categories", []),
                "rule_id": campaign.get("rule_id"),
                "description": campaign.get("description"),
                "created_at": datetime.utcnow(),
                "status": "active"
            }
            
            self.collection.insert_one(campaign_doc)
            
            # Cache codes in Redis for fast lookup
            for code in codes:
                self.r.hset(f"discount_code:{code}", mapping={
                    "campaign_id": campaign_id,
                    "discount_percent": campaign.get("discount_percent", 0),
                    "discount_amount": campaign.get("discount_amount", 0),
                    "uses": 0
                })
            
            logger.info(f"✅ Campaign '{campaign.get('campaign_name')}' created with {len(codes)} codes")
            return True
        
        except Exception as e:
            logger.error(f"❌ Error creating campaign: {e}")
            return False
    
    def validate_code(self, code: str, user_id: str, cart_value: float) -> Dict:
        """
        Xác thực mã giảm giá
        
        Returns:
        {
            "valid": True/False,
            "discount_percent": 30,
            "discount_amount": 0,
            "message": "Mã hợp lệ"
        }
        """
        try:
            # Check if code exists in cache
            code_data = self.r.hgetall(f"discount_code:{code}")
            if not code_data:
                return {"valid": False, "message": "Mã không tồn tại"}
            
            campaign_id = code_data.get("campaign_id")
            
            # Get campaign details
            campaign = self.collection.find_one({"campaign_id": campaign_id})
            if not campaign:
                return {"valid": False, "message": "Chiến dịch không tìm thấy"}
            
            # Check if expired
            valid_until = datetime.fromisoformat(campaign["valid_until"])
            if datetime.utcnow() > valid_until:
                return {"valid": False, "message": "Mã đã hết hạn"}
            
            # Check min cart value
            if cart_value < campaign.get("min_cart_value", 0):
                min_val = campaign.get("min_cart_value", 0)
                return {
                    "valid": False,
                    "message": f"Giỏ hàng phải từ {min_val:,.0f}đ"
                }
            
            # Check if user already redeemed
            redemptions = self.redemption_collection.count_documents({
                "user_id": user_id,
                "campaign_id": campaign_id
            })
            
            if redemptions >= campaign.get("uses_per_user", 1):
                return {
                    "valid": False,
                    "message": "Bạn đã sử dụng mã này rồi"
                }
            
            # Check total uses
            total_redemptions = self.redemption_collection.count_documents({
                "campaign_id": campaign_id,
                "status": "completed"
            })
            
            if total_redemptions >= campaign.get("max_uses", 1000):
                return {"valid": False, "message": "Mã đã được sử dụng hết"}
            
            # Valid code
            return {
                "valid": True,
                "campaign_id": campaign_id,
                "discount_percent": campaign.get("discount_percent", 0),
                "discount_amount": campaign.get("discount_amount", 0),
                "message": "Mã hợp lệ"
            }
        
        except Exception as e:
            logger.error(f"❌ Error validating code: {e}")
            return {"valid": False, "message": "Lỗi xác thực"}
    
    def redeem_code(self, code: str, user_id: str, order_id: str, discount_applied: float) -> bool:
        """Ghi lại việc sử dụng mã giảm giá"""
        try:
            code_data = self.r.hgetall(f"discount_code:{code}")
            if not code_data:
                logger.warning(f"Code not found: {code}")
                return False
            
            # Create redemption record
            redemption = {
                "code": code,
                "user_id": user_id,
                "order_id": order_id,
                "campaign_id": code_data.get("campaign_id"),
                "discount_applied": discount_applied,
                "redeemed_at": datetime.utcnow(),
                "status": "completed"
            }
            
            self.redemption_collection.insert_one(redemption)
            
            # Update Redis counters
            self.r.hincrby(f"discount_code:{code}", "uses", 1)
            
            logger.info(f"✅ Code {code} redeemed by {user_id} for order {order_id}")
            return True
        
        except Exception as e:
            logger.error(f"❌ Error redeeming code: {e}")
            return False
    
    def get_campaign_stats(self, campaign_id: str) -> Dict:
        """Lấy thống kê chiến dịch"""
        try:
            campaign = self.collection.find_one({"campaign_id": campaign_id})
            if not campaign:
                return {}
            
            # Count redemptions
            total_redeemed = self.redemption_collection.count_documents({
                "campaign_id": campaign_id,
                "status": "completed"
            })
            
            # Calculate revenue impact
            redemptions = list(self.redemption_collection.find({
                "campaign_id": campaign_id,
                "status": "completed"
            }))
            
            total_discount = sum(r.get("discount_applied", 0) for r in redemptions)
            
            return {
                "campaign_id": campaign_id,
                "campaign_name": campaign.get("campaign_name"),
                "total_codes": campaign.get("total_codes"),
                "redeemed": total_redeemed,
                "redemption_rate": f"{(total_redeemed / campaign.get('total_codes', 1) * 100):.1f}%",
                "total_discount_given": total_discount,
                "avg_discount_per_redemption": f"{(total_discount / total_redeemed if total_redeemed > 0 else 0):,.0f}đ",
                "status": campaign.get("status"),
                "created_at": campaign.get("created_at"),
                "valid_until": campaign.get("valid_until")
            }
        
        except Exception as e:
            logger.error(f"❌ Error getting campaign stats: {e}")
            return {}
    
    def get_user_redeem_history(self, user_id: str) -> List[Dict]:
        """Lấy lịch sử sử dụng mã của user"""
        try:
            redemptions = list(self.redemption_collection.find(
                {"user_id": user_id},
                sort=[("redeemed_at", -1)],
                limit=50
            ))
            
            # Convert ObjectId to string
            for r in redemptions:
                r["_id"] = str(r["_id"])
                r["redeemed_at"] = r["redeemed_at"].isoformat()
            
            return redemptions
        
        except Exception as e:
            logger.error(f"❌ Error getting redeem history: {e}")
            return []
    
    def apply_bulk_allocation(self, campaign_id: str, user_ids: List[str]) -> bool:
        """Phân bổ mã cho danh sách users cụ thể"""
        try:
            campaign = self.collection.find_one({"campaign_id": campaign_id})
            if not campaign:
                logger.warning(f"Campaign not found: {campaign_id}")
                return False
            
            available_codes = campaign.get("codes", [])
            allocated = 0
            
            for idx, user_id in enumerate(user_ids):
                if idx >= len(available_codes):
                    break
                
                code = available_codes[idx]
                
                # Create allocation record
                allocation = {
                    "user_id": user_id,
                    "code": code,
                    "campaign_id": campaign_id,
                    "allocated_at": datetime.utcnow(),
                    "status": "pending"
                }
                
                # Store in Redis for quick lookup
                self.r.hset(f"user_code_allocation:{user_id}:{campaign_id}", 
                           mapping={"code": code, "status": "pending"})
                
                allocated += 1
            
            logger.info(f"✅ Allocated {allocated} codes for campaign {campaign_id}")
            return True
        
        except Exception as e:
            logger.error(f"❌ Error in bulk allocation: {e}")
            return False


class PromotionScheduler:
    """Lên lịch và quản lý các chiến dịch khuyến mãi"""
    
    def __init__(self):
        self.r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        self.campaigns = mongo_db["promotions"]
        self.discount_manager = DiscountCodeManager()
    
    def schedule_promotion(self, promotion: Dict) -> bool:
        """
        Lên lịch chiến dịch khuyến mãi
        
        promotion = {
            "name": "Black Friday",
            "start_date": "2025-01-20",
            "start_time": "00:00",
            "end_date": "2025-01-22",
            "end_time": "23:59",
            "discount_percent": 30,
            "discount_codes": 1000,
            "target_segments": ["active", "at_risk"],
            "email_template": "black_friday",
            "push_enabled": True,
            "sms_enabled": True
        }
        """
        try:
            campaign_id = f"promo_{datetime.now().strftime('%Y%m%d%H%M%S')}"
            
            promo_doc = {
                "campaign_id": campaign_id,
                "name": promotion.get("name"),
                "start_date": promotion.get("start_date"),
                "start_time": promotion.get("start_time"),
                "end_date": promotion.get("end_date"),
                "end_time": promotion.get("end_time"),
                "discount_percent": promotion.get("discount_percent"),
                "discount_codes": promotion.get("discount_codes"),
                "target_segments": promotion.get("target_segments", []),
                "email_template": promotion.get("email_template"),
                "push_enabled": promotion.get("push_enabled", True),
                "sms_enabled": promotion.get("sms_enabled", False),
                "created_at": datetime.utcnow(),
                "status": "scheduled"
            }
            
            self.campaigns.insert_one(promo_doc)
            
            logger.info(f"✅ Promotion '{promotion.get('name')}' scheduled")
            return True
        
        except Exception as e:
            logger.error(f"❌ Error scheduling promotion: {e}")
            return False
    
    def activate_promotion(self, campaign_id: str) -> bool:
        """Kích hoạt chiến dịch khuyến mãi"""
        try:
            self.campaigns.update_one(
                {"campaign_id": campaign_id},
                {"$set": {"status": "active", "activated_at": datetime.utcnow()}}
            )
            
            logger.info(f"✅ Promotion {campaign_id} activated")
            return True
        
        except Exception as e:
            logger.error(f"❌ Error activating promotion: {e}")
            return False


if __name__ == "__main__":
    manager = DiscountCodeManager()
    
    # Create a sample campaign
    sample_campaign = {
        "campaign_name": "New Year Sale",
        "discount_percent": 20,
        "max_uses": 100,
        "uses_per_user": 1,
        "valid_from": "2025-01-20",
        "valid_until": "2025-01-31",
        "segments": ["active"],
        "min_cart_value": 300000,
        "description": "20% off for New Year"
    }
    
    print("Creating campaign...")
    manager.create_campaign(sample_campaign)
    
    print("\n✅ Discount Code System Ready!")
