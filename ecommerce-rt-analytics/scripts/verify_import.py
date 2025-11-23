"""
Script để kiểm tra dữ liệu đã import vào MongoDB
"""

import pymongo
from pprint import pprint

MONGO_URI = "mongodb://admin:adminpassword@localhost:27017/"
DB_NAME = "ecommerce_db"

def verify_import():
    """Verify imported data in MongoDB"""
    try:
        client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        db = client[DB_NAME]
        
        print("=" * 60)
        print("📊 MongoDB Data Verification")
        print("=" * 60)
        
        # Check products
        products_col = db["products"]
        products_count = products_col.count_documents({})
        
        print(f"\n✅ Products collection:")
        print(f"   Total documents: {products_count}")
        
        if products_count > 0:
            # Show first product
            first_product = products_col.find_one()
            print(f"\n📦 Sample product:")
            pprint(first_product)
            
            # Show categories
            categories = products_col.distinct("category")
            print(f"\n📂 Categories ({len(categories)}):")
            for cat in sorted(categories)[:10]:  # Show first 10
                count = products_col.count_documents({"category": cat})
                print(f"   • {cat}: {count} products")
            
            # Show price range
            pipeline = [
                {"$group": {
                    "_id": None,
                    "min_price": {"$min": "$pricing.discounted_price"},
                    "max_price": {"$max": "$pricing.discounted_price"},
                    "avg_price": {"$avg": "$pricing.discounted_price"}
                }}
            ]
            stats = list(products_col.aggregate(pipeline))
            if stats:
                stat = stats[0]
                print(f"\n💰 Price statistics:")
                print(f"   Min: ₹{stat['min_price']:,.0f}")
                print(f"   Max: ₹{stat['max_price']:,.0f}")
                print(f"   Avg: ₹{stat['avg_price']:,.0f}")
            
            # Show rating distribution
            pipeline = [
                {"$group": {
                    "_id": "$rating.average_rating",
                    "count": {"$sum": 1}
                }},
                {"$sort": {"_id": 1}}
            ]
            ratings = list(products_col.aggregate(pipeline))
            if ratings:
                print(f"\n⭐ Rating distribution:")
                for rating_info in ratings[:10]:
                    rating = rating_info['_id']
                    count = rating_info['count']
                    print(f"   {rating}★: {count} products")
        else:
            print("   ⚠️  No products found!")
        
        # Check customers
        customers_col = db["customers"]
        customers_count = customers_col.count_documents({})
        print(f"\n✅ Customers collection:")
        print(f"   Total documents: {customers_count}")
        
        if customers_count > 0:
            first_customer = customers_col.find_one()
            print(f"\n👤 Sample customer:")
            pprint({k: v for k, v in first_customer.items() if k != "_id"})
        
        print("\n" + "=" * 60)
        print("✨ Verification complete!")
        print("=" * 60)
        
        client.close()
        
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    verify_import()
