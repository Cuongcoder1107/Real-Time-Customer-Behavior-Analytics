"""
Script để import dữ liệu sản phẩm từ CSV file vào MongoDB
CSV format (từ Amazon): product_id, product_name, category, discounted_price, actual_price, 
                        discount_percent, rating, rating_count, about_product, img_link, product_link
"""

import os
import sys
import pandas as pd
import pymongo
from datetime import datetime, timezone
import logging

# === CẤU HÌNH LOGGING ===
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# === CẤU HÌNH KẾT NỐI ===
MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"

# === CẤU HÌNH TIỀN TỆ ===
RUPEE_TO_VND = 295.12  # Tỷ giá chuyển đổi

def get_current_time():
    """Lấy timestamp hiện tại (UTC ISO format)"""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def rupee_to_vnd(rupee_amount):
    """Convert Rupee to VND"""
    if not rupee_amount or rupee_amount == 0:
        return 0
    return round(rupee_amount * RUPEE_TO_VND, 0)

def connect_mongo():
    """Kết nối MongoDB"""
    try:
        client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        logger.info("✅ Kết nối MongoDB thành công")
        return client
    except Exception as e:
        logger.error(f"❌ Lỗi kết nối MongoDB: {e}")
        sys.exit(1)

def import_products_from_csv(csv_file, collection_name="products", clear_existing=True):
    """
    Import sản phẩm từ CSV vào MongoDB
    
    Args:
        csv_file: Đường dẫn tới file CSV
        collection_name: Tên collection trong MongoDB (default: "products")
        clear_existing: Xóa dữ liệu cũ trước import (default: True)
    """
    
    # 🔍 Xử lý đường dẫn file (support multiple locations)
    possible_paths = [
        csv_file,                                          # Đường dẫn được cung cấp
        os.path.join(os.getcwd(), csv_file),             # Folder hiện tại
        os.path.join(os.path.dirname(__file__), csv_file), # Cùng folder script (scripts/)
        os.path.join(os.path.dirname(__file__), '..', csv_file), # Folder cha (root/)
    ]
    
    csv_path = None
    for path in possible_paths:
        if os.path.exists(path):
            csv_path = path
            logger.info(f"✅ Tìm thấy file: {csv_path}")
            break
    
    # Kiểm tra file tồn tại
    if not csv_path:
        logger.error(f"❌ File không tìm thấy: {csv_file}")
        logger.error(f"\n📍 Các đường dẫn đã kiểm tra:")
        for i, path in enumerate(possible_paths, 1):
            logger.error(f"   {i}. {path}")
        logger.info(f"\n💡 Giải pháp: Đặt file {csv_file} vào folder:")
        logger.info(f"   • {os.path.dirname(__file__)} (folder scripts)")
        logger.info(f"   hoặc")
        logger.info(f"   • {os.path.dirname(os.path.dirname(__file__))} (folder root)")
        sys.exit(1)
    
    # Đọc CSV
    try:
        df = pd.read_csv(csv_path)
        logger.info(f"📄 Đã đọc {len(df)} dòng từ file CSV")
    except Exception as e:
        logger.error(f"❌ Lỗi đọc CSV: {e}")
        sys.exit(1)
    
    # Kiểm tra cột bắt buộc
    required_columns = ['product_id', 'product_name', 'category', 'img_link', 'product_link']
    missing_cols = [col for col in required_columns if col not in df.columns]
    if missing_cols:
        logger.error(f"❌ CSV thiếu cột: {missing_cols}")
        logger.error(f"Cột có sẵn: {list(df.columns)}")
        sys.exit(1)
    
    # Kết nối MongoDB
    client = connect_mongo()
    db = client[DB_NAME]
    collection = db[collection_name]
    
    # Xóa dữ liệu cũ nếu cần
    if clear_existing:
        result = collection.delete_many({})
        logger.info(f"🗑️  Đã xóa {result.deleted_count} sản phẩm cũ")
    
    # Chuẩn bị dữ liệu để insert
    products = []
    
    for idx, row in df.iterrows():
        try:
            # Chuẩn hóa giá (Convert Rupee → VND)
            actual_price_rupee = 0
            discounted_price_rupee = 0
            discount_percentage = 0
            
            # Thử parse actual_price từ Rupee
            if pd.notna(row.get('actual_price')):
                try:
                    actual_price_rupee = float(str(row['actual_price']).replace(',', '').replace('₹', '').strip())
                except:
                    actual_price_rupee = 0
            
            # Convert Rupee → VND
            actual_price = rupee_to_vnd(actual_price_rupee)
            
            # Thử parse discounted_price từ Rupee
            if pd.notna(row.get('discounted_price')):
                try:
                    discounted_price_rupee = float(str(row['discounted_price']).replace(',', '').replace('₹', '').strip())
                except:
                    discounted_price_rupee = actual_price_rupee
            
            # Convert Rupee → VND
            discounted_price = rupee_to_vnd(discounted_price_rupee)
            
            # Thử parse discount_percent
            if pd.notna(row.get('discount_percent')):
                try:
                    discount_str = str(row['discount_percent']).replace('%', '').strip()
                    discount_percentage = float(discount_str) if discount_str else 0
                except:
                    discount_percentage = 0
            
            # Chuẩn hóa rating
            try:
                rating = float(row.get('rating', 0)) if pd.notna(row.get('rating')) else 0
                rating = max(0, min(5, rating))  # Clamp between 0-5
            except:
                rating = 0
            
            # Chuẩn hóa rating_count
            try:
                rating_count = int(str(row.get('rating_count', 0)).replace(',', '')) if pd.notna(row.get('rating_count')) else 0
            except:
                rating_count = 0
            
            # Tạo document sản phẩm
            product = {
                "product_id": str(row['product_id']).strip(),
                "product_name": str(row['product_name']).strip(),
                "category": str(row['category']).strip() if pd.notna(row.get('category')) else "Other",
                
                # Pricing (đã convert sang VND)
                "pricing": {
                    "actual_price_vnd": actual_price,
                    "discounted_price_vnd": discounted_price,
                    "discount_percentage": discount_percentage,
                    "actual_price_rupee": actual_price_rupee,
                    "discounted_price_rupee": discounted_price_rupee,
                    "exchange_rate": RUPEE_TO_VND
                },
                
                # Rating
                "rating": {
                    "average_rating": rating,
                    "rating_count": rating_count
                },
                
                # Description
                "description": str(row.get('about_product', 'N/A')).strip() if pd.notna(row.get('about_product')) else "N/A",
                
                # Media
                "media": {
                    "img_link": str(row['img_link']).strip() if pd.notna(row.get('img_link')) else "",
                    "product_link": str(row['product_link']).strip() if pd.notna(row.get('product_link')) else ""
                },
                
                # Metadata
                "metadata": {
                    "created_at": get_current_time(),
                    "updated_at": get_current_time(),
                    "source": "csv_import"
                }
            }
            
            products.append(product)
            
        except Exception as e:
            logger.warning(f"⚠️  Lỗi xử lý dòng {idx + 1}: {e}")
            continue
    
    # Insert vào MongoDB
    if products:
        try:
            result = collection.insert_many(products)
            logger.info(f"✅ Đã import {len(result.inserted_ids)} sản phẩm vào MongoDB")
            
            # Tạo index
            try:
                collection.create_index("product_id", unique=True)
            except pymongo.errors.DuplicateKeyError:
                logger.warning("⚠️  Product_id không unique, tạo index không unique")
                collection.create_index("product_id")
            
            collection.create_index("category")
            logger.info("📊 Đã tạo index")
            
        except pymongo.errors.BulkWriteError as e:
            logger.error(f"❌ Lỗi khi insert: {e}")
            sys.exit(1)
    else:
        logger.warning("⚠️  Không có sản phẩm nào được xử lý")
    
    client.close()
    logger.info("✨ Import hoàn tất!")

def main():
    """Main function"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Import sản phẩm từ CSV vào MongoDB',
        epilog='''
📍 Cách sử dụng:
  python import_csv_products.py                  # Mặc định: amazon.csv
  python import_csv_products.py products.csv     # File khác
  python import_csv_products.py amazon.csv --keep-existing  # Giữ old data
        '''
    )
    parser.add_argument(
        'csv_file',
        help='File CSV (default: amazon.csv)',
        nargs='?',
        default='amazon.csv'  # 📌 MẶC ĐỊNH LÀ amazon.csv
    )
    parser.add_argument(
        '--collection',
        default='products',
        help='Tên collection MongoDB (default: products)'
    )
    parser.add_argument(
        '--keep-existing',
        action='store_true',
        help='Giữ lại dữ liệu cũ (không xóa)'
    )
    
    args = parser.parse_args()
    
    logger.info("=" * 70)
    logger.info("🚀 Import Sản phẩm từ CSV")
    logger.info("=" * 70)
    logger.info(f"📁 File: {args.csv_file}")
    logger.info(f"📊 Collection: {args.collection}")
    logger.info(f"🗑️  Clear existing: {not args.keep_existing}")
    logger.info("=" * 70)
    
    import_products_from_csv(
        csv_file=args.csv_file,
        collection_name=args.collection,
        clear_existing=not args.keep_existing
    )

if __name__ == "__main__":
    main()
