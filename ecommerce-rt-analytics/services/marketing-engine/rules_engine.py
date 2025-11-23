"""
Marketing Rules Engine
=====================================
Hệ thống định nghĩa và thực thi các rules marketing
có thể cấu hình bởi business team.
"""

import json
import yaml
import os
import redis
import logging
from datetime import datetime, time
from typing import Dict, List, Callable
from enum import Enum

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# --- ENUMS ---

class TriggerType(Enum):
    """Loại trigger cho rules"""
    CART_ABANDONED = "cart_abandoned"         # Giỏ hàng bị bỏ
    HIGH_INTENT = "high_intent"               # Người dùng xem nhiều
    LOW_CONVERSION = "low_conversion"         # Dự đoán mua thấp
    NEW_USER = "new_user"                     # Khách hàng mới
    CHURN_RISK = "churn_risk"                 # Nguy hiểm mất khách
    PRODUCT_VIEWED = "product_viewed"         # Xem sản phẩm
    PRICE_DROP = "price_drop"                 # Giá giảm
    LOW_STOCK = "low_stock"                   # Hàng sắp hết
    ANNIVERSARY = "anniversary"               # Kỷ niệm
    SEASONAL = "seasonal"                     # Theo mùa

class ActionType(Enum):
    """Loại hành động marketing"""
    SEND_EMAIL = "send_email"
    SEND_PUSH = "send_push"
    SEND_SMS = "send_sms"
    APPLY_DISCOUNT = "apply_discount"
    ADD_TO_RETARGETING = "add_to_retargeting"
    UPDATE_USER_SEGMENT = "update_user_segment"

class UserSegment(Enum):
    """Phân khúc người dùng"""
    VIP = "vip"
    NEW = "new"
    ACTIVE = "active"
    AT_RISK = "at_risk"
    CHURNED = "churned"
    CART_ABANDONERS = "cart_abandoners"
    HIGH_VALUE = "high_value"
    LOW_VALUE = "low_value"


class MarketingRule:
    """Định nghĩa một marketing rule"""
    
    def __init__(self, rule_dict: Dict):
        """
        Example rule_dict:
        {
            "id": "rule_001",
            "name": "Cart Abandonment - 30% Discount",
            "enabled": true,
            "trigger": "cart_abandoned",
            "conditions": {
                "cart_count_min": 1,
                "idle_seconds": 600,
                "segments": ["active", "at_risk"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 30,
                    "max_uses": 100
                },
                {
                    "type": "send_email",
                    "template": "cart_reminder",
                    "subject": "Quên giỏ hàng chưa?"
                }
            ],
            "priority": 10,
            "schedule": {
                "enabled": false,
                "days": ["monday", "wednesday", "friday"],
                "start_hour": 10,
                "end_hour": 18
            },
            "ab_test": {
                "enabled": true,
                "variant_a": {"discount_percent": 20},
                "variant_b": {"discount_percent": 30}
            }
        }
        """
        self.id = rule_dict.get("id")
        self.name = rule_dict.get("name")
        self.enabled = rule_dict.get("enabled", True)
        self.trigger = rule_dict.get("trigger")
        self.conditions = rule_dict.get("conditions", {})
        self.actions = rule_dict.get("actions", [])
        self.priority = rule_dict.get("priority", 5)
        self.schedule = rule_dict.get("schedule", {})
        self.ab_test = rule_dict.get("ab_test", {})
        self.created_at = rule_dict.get("created_at", datetime.utcnow().isoformat())
        self.updated_at = rule_dict.get("updated_at", datetime.utcnow().isoformat())
    
    def is_active(self) -> bool:
        """Check if rule is active based on schedule"""
        if not self.enabled:
            return False
        
        schedule = self.schedule
        if not schedule.get("enabled", False):
            return True  # No schedule restriction
        
        now = datetime.now()
        
        # Check day of week
        day_names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        current_day = day_names[now.weekday()]
        if current_day not in schedule.get("days", []):
            return False
        
        # Check time
        start_hour = schedule.get("start_hour", 0)
        end_hour = schedule.get("end_hour", 24)
        if not (start_hour <= now.hour < end_hour):
            return False
        
        return True
    
    def evaluate_conditions(self, session_data: Dict) -> bool:
        """Kiểm tra xem session có thỏa điều kiện rule không"""
        conditions = self.conditions
        
        # Check cart count
        if "cart_count_min" in conditions:
            cart_count = int(session_data.get("cart_count", 0))
            if cart_count < conditions["cart_count_min"]:
                return False
        
        # Check idle time
        if "idle_seconds" in conditions:
            current_ts = int(datetime.now().timestamp() * 1000)
            last_active = int(session_data.get("last_active", current_ts))
            idle_time = (current_ts - last_active) / 1000
            if idle_time < conditions["idle_seconds"]:
                return False
        
        # Check user segment
        if "segments" in conditions:
            user_segment = session_data.get("user_segment", "")
            if user_segment not in conditions["segments"]:
                return False
        
        # Check prediction score
        if "prediction_min" in conditions:
            prediction = int(session_data.get("prediction", -1))
            if prediction > conditions["prediction_min"]:
                return False
        
        return True
    
    def get_ab_variant(self, user_id: str) -> Dict:
        """Determine A/B test variant for user (hash-based)"""
        if not self.ab_test.get("enabled", False):
            return self.actions
        
        # Hash user_id to determine variant
        hash_val = hash(user_id + self.id) % 2
        
        if hash_val == 0:
            return self.ab_test.get("variant_a", self.actions)
        else:
            return self.ab_test.get("variant_b", self.actions)


class RulesEngine:
    """Engine để load, manage, và execute marketing rules"""
    
    def __init__(self, rules_file: str = "config/marketing_rules.json"):
        self.rules_file = rules_file
        self.rules: List[MarketingRule] = []
        self.redis_client = redis.Redis(host="localhost", port=6379, decode_responses=True)
        self.load_rules()
    
    def load_rules(self):
        """Load rules từ file config"""
        try:
            if not os.path.exists(self.rules_file):
                logger.warning(f"Rules file not found: {self.rules_file}")
                self.rules = []
                return
            
            with open(self.rules_file, 'r', encoding='utf-8') as f:
                if self.rules_file.endswith('.json'):
                    rules_data = json.load(f)
                elif self.rules_file.endswith('.yaml') or self.rules_file.endswith('.yml'):
                    rules_data = yaml.safe_load(f)
                else:
                    raise ValueError(f"Unsupported file format: {self.rules_file}")
            
            # Convert to MarketingRule objects
            self.rules = [MarketingRule(rule) for rule in rules_data.get("rules", [])]
            
            # Sort by priority (higher first)
            self.rules.sort(key=lambda r: r.priority, reverse=True)
            
            logger.info(f"✅ Loaded {len(self.rules)} marketing rules")
        
        except Exception as e:
            logger.error(f"❌ Error loading rules: {e}")
            self.rules = []
    
    def reload_rules(self):
        """Reload rules (call periodically or on config change)"""
        logger.info("🔄 Reloading marketing rules...")
        self.load_rules()
    
    def evaluate_session(self, session_id: str, session_data: Dict) -> List[Dict]:
        """
        Evaluate a session against all active rules.
        Returns list of matching actions to execute.
        """
        matching_actions = []
        
        for rule in self.rules:
            # Skip if rule not active
            if not rule.is_active():
                continue
            
            # Evaluate conditions
            if not rule.evaluate_conditions(session_data):
                continue
            
            logger.info(f"✅ Rule '{rule.name}' matched for session {session_id}")
            
            # Get A/B variant if applicable
            user_id = session_data.get("user_id")
            actions = rule.get_ab_variant(user_id)
            
            # Add metadata to actions
            for action in actions:
                action_with_meta = {
                    **action,
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "session_id": session_id,
                    "user_id": user_id,
                    "timestamp": datetime.utcnow().isoformat()
                }
                matching_actions.append(action_with_meta)
        
        return matching_actions
    
    def get_rule_by_id(self, rule_id: str) -> MarketingRule:
        """Get rule by ID"""
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None
    
    def add_rule(self, rule_dict: Dict) -> bool:
        """Add new rule (to list and file)"""
        try:
            rule = MarketingRule(rule_dict)
            self.rules.append(rule)
            self.rules.sort(key=lambda r: r.priority, reverse=True)
            self._save_rules_to_file()
            logger.info(f"✅ Rule '{rule.name}' added")
            return True
        except Exception as e:
            logger.error(f"❌ Error adding rule: {e}")
            return False
    
    def update_rule(self, rule_id: str, updates: Dict) -> bool:
        """Update existing rule"""
        try:
            rule = self.get_rule_by_id(rule_id)
            if not rule:
                logger.error(f"Rule not found: {rule_id}")
                return False
            
            # Update attributes
            for key, value in updates.items():
                if hasattr(rule, key):
                    setattr(rule, key, value)
            
            rule.updated_at = datetime.utcnow().isoformat()
            self._save_rules_to_file()
            logger.info(f"✅ Rule '{rule.name}' updated")
            return True
        except Exception as e:
            logger.error(f"❌ Error updating rule: {e}")
            return False
    
    def delete_rule(self, rule_id: str) -> bool:
        """Delete rule"""
        try:
            self.rules = [r for r in self.rules if r.id != rule_id]
            self._save_rules_to_file()
            logger.info(f"✅ Rule {rule_id} deleted")
            return True
        except Exception as e:
            logger.error(f"❌ Error deleting rule: {e}")
            return False
    
    def disable_rule(self, rule_id: str) -> bool:
        """Disable rule without deleting"""
        return self.update_rule(rule_id, {"enabled": False})
    
    def enable_rule(self, rule_id: str) -> bool:
        """Enable rule"""
        return self.update_rule(rule_id, {"enabled": True})
    
    def _save_rules_to_file(self):
        """Save current rules to file"""
        try:
            rules_data = {
                "rules": [self._rule_to_dict(r) for r in self.rules],
                "updated_at": datetime.utcnow().isoformat()
            }
            
            # Ensure directory exists
            os.makedirs(os.path.dirname(self.rules_file), exist_ok=True)
            
            with open(self.rules_file, 'w', encoding='utf-8') as f:
                json.dump(rules_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"❌ Error saving rules: {e}")
    
    def _rule_to_dict(self, rule: MarketingRule) -> Dict:
        """Convert rule to dictionary"""
        return {
            "id": rule.id,
            "name": rule.name,
            "enabled": rule.enabled,
            "trigger": rule.trigger,
            "conditions": rule.conditions,
            "actions": rule.actions,
            "priority": rule.priority,
            "schedule": rule.schedule,
            "ab_test": rule.ab_test,
            "created_at": rule.created_at,
            "updated_at": rule.updated_at
        }
    
    def get_all_rules(self) -> List[Dict]:
        """Get all rules as dictionaries"""
        return [self._rule_to_dict(r) for r in self.rules]
    
    def get_rule_stats(self, rule_id: str) -> Dict:
        """Get execution statistics for a rule"""
        stats_key = f"rule_stats:{rule_id}"
        stats = self.redis_client.hgetall(stats_key)
        return {
            "rule_id": rule_id,
            "triggered": int(stats.get("triggered", 0)),
            "actions_executed": int(stats.get("actions_executed", 0)),
            "conversions": int(stats.get("conversions", 0)),
            "revenue": float(stats.get("revenue", 0))
        }
    
    def log_rule_execution(self, rule_id: str, user_id: str, result: str):
        """Log rule execution for audit trail"""
        log_entry = {
            "rule_id": rule_id,
            "user_id": user_id,
            "result": result,
            "timestamp": datetime.utcnow().isoformat()
        }
        
        # Save to Redis (last 1000 executions)
        self.redis_client.lpush(f"rule_executions:{rule_id}", json.dumps(log_entry))
        self.redis_client.ltrim(f"rule_executions:{rule_id}", 0, 999)
        
        # Also increment stats
        self.redis_client.hincrby(f"rule_stats:{rule_id}", "triggered", 1)


# ============================================================
# Example Usage & Default Rules
# ============================================================

DEFAULT_RULES = {
    "rules": [
        {
            "id": "rule_cart_abandon_30",
            "name": "Cart Abandonment - 30% Discount",
            "enabled": True,
            "trigger": "cart_abandoned",
            "conditions": {
                "cart_count_min": 1,
                "idle_seconds": 1800,  # 30 minutes
                "segments": ["active", "at_risk"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 30,
                    "max_uses": 500,
                    "valid_days": 3
                },
                {
                    "type": "send_email",
                    "template": "cart_reminder_30",
                    "subject": "💰 Giảm 30% cho đơn hàng của bạn!",
                    "priority": "high"
                }
            ],
            "priority": 10,
            "schedule": {
                "enabled": False
            },
            "ab_test": {
                "enabled": True,
                "variant_a": {"discount_percent": 20},
                "variant_b": {"discount_percent": 30}
            }
        },
        {
            "id": "rule_high_intent_upsell",
            "name": "High Intent Users - Upsell Offer",
            "enabled": True,
            "trigger": "high_intent",
            "conditions": {
                "revisit_min": 3,
                "prediction_max": 0,  # Low conversion prediction
                "segments": ["active"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 15,
                    "max_uses": 300,
                    "valid_days": 2
                },
                {
                    "type": "send_email",
                    "template": "upsell_offer",
                    "subject": "🎁 Ưu đãi độc quyền cho bạn",
                    "priority": "medium"
                }
            ],
            "priority": 8,
            "schedule": {"enabled": False}
        },
        {
            "id": "rule_new_user_welcome",
            "name": "New Users - Welcome Discount",
            "enabled": True,
            "trigger": "new_user",
            "conditions": {
                "user_age_days_max": 7,
                "segments": ["new"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 10,
                    "max_uses": 1000,
                    "valid_days": 30
                },
                {
                    "type": "send_email",
                    "template": "welcome",
                    "subject": "👋 Chào mừng! Giảm 10% ngay",
                    "priority": "high"
                }
            ],
            "priority": 6,
            "schedule": {"enabled": False}
        },
        {
            "id": "rule_churn_risk_retention",
            "name": "Churn Risk - Retention Offer",
            "enabled": True,
            "trigger": "churn_risk",
            "conditions": {
                "days_since_purchase_min": 90,
                "segments": ["at_risk"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 25,
                    "max_uses": 200,
                    "valid_days": 7
                },
                {
                    "type": "send_email",
                    "template": "churn_retention",
                    "subject": "📢 Chúng tôi nhớ bạn! Giảm 25%",
                    "priority": "urgent"
                },
                {
                    "type": "send_push",
                    "message": "Bạn bị bỏ quên? Giảm 25% chờ bạn!"
                }
            ],
            "priority": 9,
            "schedule": {"enabled": False}
        },
        {
            "id": "rule_low_stock_urgency",
            "name": "Low Stock - Create Urgency",
            "enabled": True,
            "trigger": "low_stock",
            "conditions": {
                "stock_percent_max": 0.2  # Less than 20%
            },
            "actions": [
                {
                    "type": "send_push",
                    "message": "⏰ Sắp hết hàng! Còn chút nữa thôi!",
                    "priority": "urgent"
                },
                {
                    "type": "add_to_retargeting",
                    "segment": "scarcity_urgency",
                    "campaign": "last_chance"
                }
            ],
            "priority": 7,
            "schedule": {"enabled": False}
        },
        {
            "id": "rule_low_conversion_incentive",
            "name": "Low Conversion Prediction - Incentive",
            "enabled": True,
            "trigger": "low_conversion",
            "conditions": {
                "prediction_max": -1,  # Predict won't buy
                "cart_count_min": 1,
                "segments": ["active", "at_risk"]
            },
            "actions": [
                {
                    "type": "apply_discount",
                    "discount_percent": 20,
                    "max_uses": 400,
                    "valid_days": 1  # Only today
                },
                {
                    "type": "send_email",
                    "template": "last_chance",
                    "subject": "⚡ Ưu đãi 24h - Hãy nhanh tay!",
                    "priority": "urgent"
                }
            ],
            "priority": 5,
            "schedule": {"enabled": False}
        }
    ]
}


if __name__ == "__main__":
    # Example usage
    engine = RulesEngine("config/marketing_rules.json")
    
    # Print all active rules
    print("\n📋 Active Marketing Rules:")
    for rule in engine.rules:
        if rule.enabled:
            print(f"  {rule.id}: {rule.name} (Priority: {rule.priority})")
    
    # Evaluate a sample session
    sample_session = {
        "session_id": "sess_001",
        "user_id": "user_001",
        "cart_count": 2,
        "last_active": int((datetime.now().timestamp() - 3600) * 1000),  # 1 hour ago
        "prediction": -1,
        "user_segment": "active"
    }
    
    print("\n🔍 Evaluating session...")
    actions = engine.evaluate_session("sess_001", sample_session)
    print(f"  Matched {len(actions)} actions")
    for action in actions:
        print(f"    - {action.get('type')}: {action.get('rule_name')}")
