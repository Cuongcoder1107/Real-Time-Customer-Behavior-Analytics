import os
import requests
import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql.functions import from_json, col, year, month, dayofmonth, to_timestamp, coalesce, lit, create_map, window, desc
from pyspark.sql.types import StructType, StructField, StringType, LongType, MapType
import redis
import pymongo
from pymongo import UpdateOne
import json
from datetime import datetime

# --- CẤU HÌNH ---
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:adminpassword@mongodb:27017/")
AI_API_URL = "http://ai-service:8000/predict"
TOPIC = "clickstream"

# === CẤU HÌNH TIỀN TỆ ===
RUPEE_TO_VND = 295.12  # Tỷ giá chuyển đổi

MINIO_ENDPOINT = "http://minio:9000"
ACCESS_KEY = "minioadmin"
SECRET_KEY = "minioadmin"
DATA_LAKE_PATH = "s3a://data-lake/cleaned/clickstream"
CHECKPOINT_PATH = "s3a://data-lake/checkpoints/clickstream"

r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

# MongoDB connection
try:
    mongo_client = pymongo.MongoClient(MONGO_URI)
    mongo_db = mongo_client["ecommerce_db"]
    customers_col = mongo_db["customers"]
    print(f"✅ MongoDB connected: {MONGO_URI}")
except Exception as e:
    print(f"⚠️ MongoDB connection error: {e}")
    mongo_client = None

def call_ai_prediction(session_id, features):
    try:
        response = requests.post(AI_API_URL, json=features, timeout=1)
        if response.status_code == 200:
            result = response.json()
            r.hset(f"session:{session_id}", "prediction", result["user_will_buy"])
            color = "\033[92m" if result["user_will_buy"] == 1 else "\033[91m"
            reset = "\033[0m"
            print(f"🤖 AI Prediction for {session_id}: {color}{result['user_will_buy']}{reset}")
    except:
        pass

def process_trending_batch(df, epoch_id):
    print(f"--- Processing Trending Batch: {epoch_id} ---")
    top_products = df.orderBy(desc("count")).limit(10).collect()
    r.delete("trending_products")
    for row in top_products:
        pid = row["product_id"]
        view_count = row["count"]
        if pid:
            r.zadd("trending_products", {pid: view_count})
    if top_products:
        print(f"🔥 Trending Leader: {top_products[0]['product_id']} ({top_products[0]['count']} views)")

def save_events_to_mongodb(events_batch):
    """Save events to MongoDB"""
    if not mongo_client or not events_batch:
        return
    
    try:
        events_col = mongo_db["events"]
        events_col.insert_many(events_batch, ordered=False)
        print(f"✅ Saved {len(events_batch)} events to MongoDB")
    except Exception as e:
        print(f"⚠️ MongoDB events insert error: {e}")

def save_fraud_alerts_to_mongodb(fraud_alerts_batch):
    """Save fraud alerts to MongoDB for historical tracking"""
    if not mongo_client or not fraud_alerts_batch:
        return
    
    try:
        fraud_col = mongo_db["fraud_alerts"]
        fraud_col.insert_many(fraud_alerts_batch, ordered=False)
        print(f"✅ Saved {len(fraud_alerts_batch)} fraud alerts to MongoDB")
    except Exception as e:
        print(f"⚠️ MongoDB fraud alerts insert error: {e}")

def save_funnel_metrics_to_mongodb(funnel_metrics_batch):
    """Save daily funnel metrics to MongoDB"""
    if not mongo_client or not funnel_metrics_batch:
        return
    
    try:
        funnel_col = mongo_db["funnel_metrics"]
        funnel_col.insert_many(funnel_metrics_batch, ordered=False)
        print(f"✅ Saved {len(funnel_metrics_batch)} funnel metrics to MongoDB")
    except Exception as e:
        print(f"⚠️ MongoDB funnel metrics insert error: {e}")

def process_batch(df, epoch_id):
    print(f"--- Processing Main Batch: {epoch_id} (Rows: {df.count()}) ---")
    df.cache()
    
    # OPTIMIZATION: Limit rows để giảm processing time
    rows = df.limit(1000).collect()  # Max 1000 events/batch
    
    if not rows:
        print("⏭️ No rows to process")
        return
    
    session_updates = {}
    user_stats = {}  # Theo dõi stats của từng user
    events_batch = []  # Batch events để ghi vào MongoDB
    mongo_updates = []  # Batch MongoDB updates

    for row in rows:
        event = row.asDict(recursive=True)
        session_id = event.get("session_id")
        if not session_id: continue
        
        redis_key = f"session:{session_id}"
        ts_obj = event.get("timestamp_ts")
        if not ts_obj: continue 
        ts_val = int(ts_obj.timestamp() * 1000)
        
        event_type = event.get("event_type")
        props = event.get("properties", {})
        user_id = event.get("user_id")

        # 📊 Theo dõi stats user cho MongoDB update
        if user_id not in user_stats:
            user_stats[user_id] = {
                "total_sessions": 0,
                "total_orders": 0,
                "viewed": False,
                "added_to_cart": False,
                "purchased": False,
                "viewed_products": set(),
                "favorite_categories": set()
            }

        if not r.exists(redis_key):
            r.hset(redis_key, mapping={
                "user_id": user_id,
                "start_time": ts_val,
                "total_views": 0,
                "cart_count": 0,
                "prediction": -1,
                "has_viewed": 0,
                "has_cart": 0,
                "has_checkout": 0,
                "has_purchase": 0
            })
            r.expire(redis_key, 1800)

        r.hset(redis_key, "last_active", ts_val)
        
        if event_type in ["page_view", "product_view"]:
            r.hincrby(redis_key, "total_views", 1)
            r.hset(redis_key, "has_viewed", 1)
            user_stats[user_id]["viewed"] = True
            if event_type == "product_view" and props and "product_id" in props:
                pid = props["product_id"]
                cat = props.get("category", "Unknown")
                revisit_key = f"revisit:{session_id}"
                r.hincrby(revisit_key, pid, 1) 
                r.expire(revisit_key, 1800)
                user_stats[user_id]["viewed_products"].add(pid)
                user_stats[user_id]["favorite_categories"].add(cat)
        elif event_type == "add_to_cart":
            r.hincrby(redis_key, "cart_count", 1)
            r.hset(redis_key, "has_cart", 1)
            user_stats[user_id]["added_to_cart"] = True
            if props and "product_id" in props:
                r.sadd(f"cart:{user_id}", props["product_id"])
        elif event_type == "remove_from_cart":
            current_count = int(r.hget(redis_key, "cart_count") or 0)
            if current_count > 0:
                r.hincrby(redis_key, "cart_count", -1)
            if props and "product_id" in props:
                r.srem(f"cart:{user_id}", props["product_id"])
        elif event_type == "begin_checkout":
            r.hset(redis_key, "has_checkout", 1)
        elif event_type == "payment_attempt":
            # 🚨 Fraud Detection: Track payment attempts
            r.hincrby(redis_key, "payment_attempt_count", 1)
        elif event_type == "purchase":
            r.hset(redis_key, "has_purchase", 1)
            user_stats[user_id]["purchased"] = True
            user_stats[user_id]["total_orders"] += 1
            
            # 📦 Recommendation: Track purchase for FBT
            if props and "product_ids" in props:
                purchased_items = props["product_ids"]
                if isinstance(purchased_items, list) and len(purchased_items) > 0:
                    purchase_data = {
                        "user_id": user_id,
                        "products": purchased_items,
                        "timestamp": ts_val
                    }
                    r.rpush("pending_purchases", json.dumps(purchase_data))

        # 🚨 Fraud Detection: Track cart behavior
        if event_type == "add_to_cart":
            r.hincrby(redis_key, "cart_add_count", 1)
        elif event_type == "remove_from_cart":
            r.hincrby(redis_key, "cart_remove_count", 1)
        
        # 🚨 Fraud Detection: Log session events for rapid click detection
        event_log = {
            "type": event_type,
            "ts": ts_val,
            "product_id": props.get("product_id", "N/A")
        }
        import json
        r.lpush(f"session_events:{session_id}", json.dumps(event_log))
        r.ltrim(f"session_events:{session_id}", 0, 99)  # Keep last 100 events

        r.hset(redis_key, "funnel_stage", event_type)
        session_updates[session_id] = True

    # 📊 GHI EVENTS VÀO MONGODB
    for row in rows:
        event = row.asDict(recursive=True)
        event_doc = {
            "event_id": event.get("event_id"),
            "timestamp": int(event.get("timestamp_ts").timestamp() * 1000) if event.get("timestamp_ts") else None,
            "user_id": event.get("user_id"),
            "session_id": event.get("session_id"),
            "event_type": event.get("event_type"),
            "properties": event.get("properties", {}),
            "created_at": datetime.utcnow()
        }
        events_batch.append(event_doc)
    
    # Ghi batch events vào MongoDB
    if events_batch:
        save_events_to_mongodb(events_batch)
        
        # Ghi thống kê vào Redis
        purchase_events = [e for e in events_batch if e["event_type"] == "purchase"]
        if purchase_events:
            r.incrby("total_transactions", len(purchase_events))
            
            # Tính tổng doanh thu (Convert Rupee → VND)
            total_rev_rupee = sum([
                float(e["properties"].get("total_amount", 0)) 
                for e in purchase_events
            ])
            total_rev_vnd = int(total_rev_rupee * RUPEE_TO_VND)
            r.incrby("total_revenue", total_rev_vnd)

    # 📊 CẬP NHẬT MONGODB - Batch write thay vì update từng cái (OPTIMIZE)
    # TÍnh tổng tiền chi tiêu từ purchase events
    purchase_amount_by_user = {}
    for event in events_batch:
        if event["event_type"] == "purchase":
            user_id = event.get("user_id")
            if user_id:
                amount = float(event.get("properties", {}).get("total_amount", 0))
                purchase_amount_by_user[user_id] = purchase_amount_by_user.get(user_id, 0) + amount
    
    mongo_updates = []
    for user_id, stats in user_stats.items():
        if stats["viewed"]:  # Chỉ update nếu user có activity
            update_doc = {
                "$inc": {
                    "behavior_stats.total_sessions": 1,
                    "behavior_stats.total_orders": stats["total_orders"]
                },
                "$set": {"metadata.updated_at": str(pd.Timestamp.now(tz='UTC'))}
            }
            
            # Nếu user có purchase, cập nhật purchase_history
            if user_id in purchase_amount_by_user:
                update_doc["$inc"]["purchase_history.total_spent"] = purchase_amount_by_user[user_id]
                update_doc["$push"] = {
                    "purchase_history.transactions": {
                        "date": datetime.utcnow(),
                        "amount": purchase_amount_by_user[user_id]
                    }
                }
            
            mongo_updates.append(UpdateOne(
                {"user_id": user_id},
                update_doc
            ))
    
    # Bulk write thay vì loop update
    if mongo_updates:
        try:
            customers_col.bulk_write(mongo_updates, ordered=False)
            print(f"✅ Bulk updated {len(mongo_updates)} customers (including {len(purchase_amount_by_user)} with purchases)")
        except Exception as e:
            print(f"⚠️ Bulk write error: {e}")

    for session_id in session_updates.keys():
        state = r.hgetall(f"session:{session_id}")
        if state:
            start = int(state.get("start_time", 0))
            last = int(state.get("last_active", 0))
            features = {
                "total_views": int(state.get("total_views", 0)),
                "cart_count": int(state.get("cart_count", 0)),
                "session_duration": (last - start) / 1000.0
            }
            call_ai_prediction(session_id, features)

    # 🚨 FRAUD ALERTS - Lấy từ Redis và lưu vào MongoDB
    try:
        fraud_alerts_raw = r.lrange("fraud_alerts_recent", 0, -1)
        fraud_alerts_batch = []
        
        for alert_str in fraud_alerts_raw:
            try:
                alert = json.loads(alert_str)
                fraud_doc = {
                    "timestamp": alert.get("timestamp", int(datetime.utcnow().timestamp() * 1000)),
                    "user_id": alert.get("user_id"),
                    "session_id": alert.get("session_id", "N/A"),
                    "fraud_type": alert.get("fraud_type"),
                    "risk_score": float(alert.get("risk_score", 0)),
                    "details": alert.get("details", {}),
                    "created_at": datetime.utcnow()
                }
                fraud_alerts_batch.append(fraud_doc)
            except:
                pass
        
        if fraud_alerts_batch:
            save_fraud_alerts_to_mongodb(fraud_alerts_batch)
    except Exception as e:
        print(f"⚠️ Fraud alerts processing error: {e}")

    # 📊 FUNNEL METRICS - Tính daily funnel stats
    try:
        funnel_metrics_batch = []
        
        # Count events by type từ events_batch
        event_type_counts = {}
        for event in events_batch:
            et = event.get("event_type")
            event_type_counts[et] = event_type_counts.get(et, 0) + 1
        
        # Tính conversion rates
        views = event_type_counts.get("product_view", 0) + event_type_counts.get("page_view", 0)
        carts = event_type_counts.get("add_to_cart", 0)
        checkouts = event_type_counts.get("begin_checkout", 0)
        purchases = event_type_counts.get("purchase", 0)
        
        # Tính rates
        view_to_cart_rate = (carts / views * 100) if views > 0 else 0
        cart_to_checkout_rate = (checkouts / carts * 100) if carts > 0 else 0
        checkout_to_purchase_rate = (purchases / checkouts * 100) if checkouts > 0 else 0
        
        # Lưu funnel metric
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        funnel_metric = {
            "date": today,
            "timestamp": int(today.timestamp() * 1000),
            "views": views,
            "add_to_cart": carts,
            "begin_checkout": checkouts,
            "purchases": purchases,
            "view_to_cart_rate": round(view_to_cart_rate, 2),
            "cart_to_checkout_rate": round(cart_to_checkout_rate, 2),
            "checkout_to_purchase_rate": round(checkout_to_purchase_rate, 2),
            "total_revenue": float(r.get("total_revenue") or 0),
            "created_at": datetime.utcnow()
        }
        funnel_metrics_batch.append(funnel_metric)
        
        if funnel_metrics_batch:
            save_funnel_metrics_to_mongodb(funnel_metrics_batch)
    except Exception as e:
        print(f"⚠️ Funnel metrics processing error: {e}")

    if df.count() > 0:
        print(f"Writing {df.count()} cleaned events to Data Lake...")
        df.withColumn("year", year(col("timestamp_ts"))) \
          .withColumn("month", month(col("timestamp_ts"))) \
          .withColumn("day", dayofmonth(col("timestamp_ts"))) \
          .write.mode("append").partitionBy("year", "month", "day").parquet(DATA_LAKE_PATH)
    
    df.unpersist()  # 📊 Xóa cache để giải phóng memory

def main():
    spark = SparkSession.builder \
        .appName("EcommerceRealTimeAnalytics") \
        .master("local[*]") \
        .config("spark.jars.packages", "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.0,org.apache.hadoop:hadoop-aws:3.3.4") \
        .config("spark.driver.memory", "4g") \
        .config("spark.executor.memory", "4g") \
        .config("spark.memory.fraction", "0.6") \
        .config("spark.memory.storageFraction", "0.5") \
        .config("spark.shuffle.memoryFraction", "0.3") \
        .config("spark.hadoop.fs.s3a.endpoint", MINIO_ENDPOINT) \
        .config("spark.hadoop.fs.s3a.access.key", ACCESS_KEY) \
        .config("spark.hadoop.fs.s3a.secret.key", SECRET_KEY) \
        .config("spark.hadoop.fs.s3a.path.style.access", "true") \
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem") \
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false") \
        .getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    json_schema = StructType([
        StructField("event_id", StringType()),
        StructField("timestamp", StringType()), 
        StructField("user_id", StringType()),
        StructField("session_id", StringType()),
        StructField("event_type", StringType()),
        StructField("properties", MapType(StringType(), StringType()))
    ])

    kafka_df = spark.readStream \
        .format("kafka") \
        .option("kafka.bootstrap.servers", KAFKA_BOOTSTRAP_SERVERS) \
        .option("subscribe", TOPIC) \
        .option("startingOffsets", "latest") \
        .load()

    raw_df = kafka_df.select(
        from_json(col("value").cast("string"), json_schema).alias("data")
    ).select("data.*") \
     .withColumn("timestamp_ts", to_timestamp(col("timestamp")))

    # 1. Cleaning & Deduplication (Định nghĩa Watermark DUY NHẤT ở đây)
    # Watermark 10 phút cho deduplication
    deduplicated_df = raw_df \
        .withWatermark("timestamp_ts", "10 minutes") \
        .dropDuplicates(["event_id"])

    cleaned_df = deduplicated_df.withColumn(
        "properties", 
        coalesce(col("properties"), create_map().cast(MapType(StringType(), StringType())))
    )

    # 2. Main Processing (Thừa hưởng watermark 10p từ trên)
    query_main = cleaned_df.writeStream \
        .foreachBatch(process_batch) \
        .trigger(processingTime="80 seconds") \
        .option("checkpointLocation", CHECKPOINT_PATH) \
        .start()

    # 3. Trending Processing (Cũng thừa hưởng watermark 10p từ trên)
    # LƯU Ý: Không được gọi .withWatermark() lần nữa ở đây
    trending_df = cleaned_df \
        .filter(col("event_type") == "product_view") \
        .select(col("properties").getItem("product_id").alias("product_id"), col("timestamp_ts")) \
        .filter(col("product_id").isNotNull()) \
        .groupBy(
            window(col("timestamp_ts"), "5 minutes", "1 minute"),
            col("product_id")
        ).count()

    query_trending = trending_df.writeStream \
        .outputMode("update") \
        .foreachBatch(process_trending_batch) \
        .trigger(processingTime="80 seconds") \
        .option("checkpointLocation", CHECKPOINT_PATH + "_trending") \
        .start()

    spark.streams.awaitAnyTermination()

if __name__ == "__main__":
    main()