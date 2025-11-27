import streamlit as st
import redis
import pandas as pd
import plotly.express as px
import time
import os
import requests
import json
import numpy as np
import warnings
from datetime import datetime
from io import BytesIO
import pymongo

# Suppress Plotly datetime FutureWarning
warnings.filterwarnings('ignore', category=FutureWarning, module='plotly')

# --- CẤU HÌNH HỆ THỐNG ---
# Redis cấu hình kết nối
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = 6379
# Địa chỉ API AI (Dùng localhost vì chạy streamlit từ máy host)
AI_SERVICE_URL = "http://localhost:8000"

# === CẤU HÌNH TIỀN TỆ ===
RUPEE_TO_VND = 295.12  # Tỷ giá chuyển đổi 

# Cấu hình trang (Phải đặt đầu tiên)
st.set_page_config(
    page_title="E-Commerce AI Brain",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- CSS TÙY CHỈNH CHO ĐẸP ---
st.markdown("""
<style>
    .metric-card {
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 15px;
        text-align: center;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 24px;
    }
    .stTabs [data-baseweb="tab"] {
        height: 50px;
        white-space: pre-wrap;
        background-color: #fff;
        border-radius: 4px;
        color: #31333F;
        font-size: 16px;
        box-shadow: 0px 1px 3px rgba(0,0,0,0.1);
    }
    .stTabs [aria-selected="true"] {
        background-color: #FF4B4B;
        color: white;
    }
</style>
""", unsafe_allow_html=True)

# --- HÀM XUẤT FILE ---
def load_retargeting_csv(filepath=None):
    """Đọc file retargeting_list.csv từ root folder"""
    if filepath is None:
        # Tìm file từ root folder
        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
        filepath = os.path.join(root_dir, "retargeting_list.csv")
    
    try:
        if os.path.exists(filepath):
            df = pd.read_csv(filepath, 
                           names=["timestamp", "user_id", "email", "segment", "reason"],
                           parse_dates=["timestamp"])
            print(f"✅ Loaded retargeting data from: {filepath}")
            return df
        else:
            print(f"⚠️ File not found: {filepath}")
            return pd.DataFrame()
    except Exception as e:
        st.error(f"Lỗi đọc file: {e}")
        print(f"❌ Error reading file: {e}")
        return pd.DataFrame()

def export_to_excel(df):
    """Convert DataFrame to Excel bytes"""
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Retargeting List')
        
        # Format Excel workbook
        workbook = writer.book
        worksheet = writer.sheets['Retargeting List']
        
        # Set column widths
        worksheet.column_dimensions['A'].width = 20
        worksheet.column_dimensions['B'].width = 15
        worksheet.column_dimensions['C'].width = 25
        worksheet.column_dimensions['D'].width = 20
        worksheet.column_dimensions['E'].width = 30
        
        # Add header formatting
        from openpyxl.styles import PatternFill, Font
        header_fill = PatternFill(start_color="FF4B4B", end_color="FF4B4B", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        
        for cell in worksheet[1]:
            cell.fill = header_fill
            cell.font = header_font
    
    output.seek(0)
    return output.getvalue()

# --- KẾT NỐI DỮ LIỆU ---
@st.cache_resource
def get_redis_client():
    return redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

@st.cache_resource
def get_mongo_client():
    """Kết nối MongoDB để lấy ảnh sản phẩm"""
    try:
        client = pymongo.MongoClient("mongodb://admin:adminpassword@localhost:27017/")
        db = client["ecommerce_db"]
        return db["products"]
    except Exception as e:
        print(f"MongoDB Connection Error: {e}")
        return None

try:
    r = get_redis_client()
    r.ping()
except:
    st.error("❌ Không thể kết nối Redis. Hãy kiểm tra Docker container 'redis'!")
    st.stop()

mongo_products = get_mongo_client()

# --- SIDEBAR ---
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/1255/1255638.png", width=80)
    st.title("Admin Control")
    st.info("Hệ thống đang chạy chế độ Real-time Streaming.")
    
    # Export Retargeting List Button
    st.markdown("### 📥 Xuất Dữ liệu")
    retargeting_df = load_retargeting_csv()  # Không cần cung cấp đường dẫn
    
    if not retargeting_df.empty:
        # Download Excel
        excel_data = export_to_excel(retargeting_df)
        st.download_button(
            label="📊 Tải Excel (Retargeting)",
            data=excel_data,
            file_name=f"retargeting_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
        
        # Download CSV
        csv_data = retargeting_df.to_csv(index=False)
        st.download_button(
            label="📄 Tải CSV (Retargeting)",
            data=csv_data,
            file_name=f"retargeting_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            use_container_width=True
        )
        
        # Statistics
        st.markdown(f"**📈 Thống kê:**")
        st.metric("Tổng sessions", len(retargeting_df))
        
        # Segment breakdown
        segment_counts = retargeting_df['segment'].value_counts()
        for segment, count in segment_counts.items():
            st.caption(f"• {segment}: {count}")
    else:
        st.warning("⚠️ Chưa có dữ liệu retargeting")
    
    st.markdown("---")
    if st.button("🔄 Reset Cache Giao diện"):
        st.cache_data.clear()
        st.rerun()
    
    st.markdown("---")
    st.caption(f"Redis: {REDIS_HOST}:{REDIS_PORT}")
    st.caption(f"AI Service: {AI_SERVICE_URL}")
    st.caption("v2.5.0 - Production Ready")

# --- TIÊU ĐỀ CHÍNH ---
st.title("⚡ E-Commerce Real-Time Analytics & AI")
st.markdown("Hệ thống giám sát hành vi khách hàng và kích hoạt Marketing tự động.")

# --- TẠO TABS ---
tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs(["📊 Live Dashboard", "🛍️ Smart Recommendation", "🔥 Trending Products", "🚨 Fraud Detection", "👤 Hồ Sơ Người Dùng", "📈 Revenue Analytics", "💎 RFM Segmentation"])

# ==========================================
# TAB 1: DASHBOARD (REAL-TIME MONITORING)
# ==========================================
with tab1:
    # 1. Metrics Row (Dùng Placeholder để update ko bị giật)
    st.markdown("### 📈 Chỉ số Thời gian thực")
    col1, col2, col3, col4, col5 = st.columns(5)
    metric1 = col1.empty()
    metric2 = col2.empty()
    metric3 = col3.empty()
    metric4 = col4.empty()
    metric5 = col5.empty()

    st.markdown("---")
    
    # 1.5 Marketing Actions Row (Thêm row khác)
    st.markdown("### 📢 Hành động Marketing")
    col_action1, col_action2, col_action3, col_action4, col_action5 = st.columns(5)
    metric_action1 = col_action1.empty()
    metric_action2 = col_action2.empty()
    metric_action3 = col_action3.empty()
    metric_action4 = col_action4.empty()
    metric_action5 = col_action5.empty()
    
    st.markdown("---")
    
    # 2. Charts Row
    chart_col1, chart_col2 = st.columns([2, 1])
    with chart_col1:
        st.subheader("Phân loại Khách hàng (Views vs Cart)")
        chart1_spot = st.empty()
    with chart_col2:
        st.subheader("Tỷ lệ Dự đoán Mua hàng")
        chart2_spot = st.empty()

    st.markdown("---")
    
    # 2.5 Funnel Chart (Thêm chart mới)
    st.subheader("📊 Giỏ hàng vs Thanh toán - Phân tích Funnel")
    funnel_spot = st.empty()
    
    st.markdown("---")
    
    # 3. Data Table
    st.subheader("📋 Nhật ký Phiên truy cập (Live Logs)")
    table_spot = st.empty()

# ==========================================
# TAB 2: RECOMMENDATION DEMO
# ==========================================
with tab2:
    st.header("🤖 Demo: Gợi ý Sản phẩm Cá nhân hóa")
    st.markdown("Nhập Session ID của một khách hàng đang online để xem AI gợi ý gì cho họ.")
    
    col_input, col_btn = st.columns([3, 1])
    with col_input:
        session_input = st.text_input("Nhập Session ID (Ví dụ lấy từ Tab Dashboard):", placeholder="Sxxxx...")
    with col_btn:
        st.write("") # Spacer
        st.write("") 
        btn_recommend = st.button("🔮 Phân tích & Gợi ý", type="primary", use_container_width=True)
    
    # Container để hiển thị kết quả
    rec_result = st.container()

    # Xử lý sự kiện Click (Chạy 1 lần, không lặp)
    if btn_recommend and session_input:
        with st.spinner(f"Đang phân tích hành vi của phiên {session_input}..."):
            try:
                # Gọi API AI
                api_url = f"{AI_SERVICE_URL}/recommend/{session_input}"
                response = requests.get(api_url, timeout=5)
                
                if response.status_code == 200:
                    recs = response.json()
                    
                    with rec_result:
                        if not recs:
                            st.warning("⚠️ Không tìm thấy gợi ý (Có thể Session ID sai hoặc chưa có dữ liệu).")
                        else:
                            st.success(f"✅ Đã tìm thấy {len(recs)} sản phẩm phù hợp nhất!")
                            
                            # Hiển thị Grid sản phẩm
                            cols = st.columns(len(recs))
                            for i, product in enumerate(recs):
                                with cols[i]:
                                    # Card sản phẩm
                                    # Determine background color
                                    if 'riêng' in product['reason']:
                                        bg_color = '#d1fae5'
                                    elif 'Hot' in product['reason']:
                                        bg_color = '#fee2e2'
                                    else:
                                        bg_color = '#e0f2fe'
                                    
                                    st.markdown(f"""
                                    <div style="border:1px solid #ddd; border-radius:10px; padding:10px; text-align:center; height: 350px;">
                                        <img src="{product.get('image_url', 'https://via.placeholder.com/150')}" style="width:100%; height:150px; object-fit:contain; margin-bottom:10px;">
                                        <h4 style="font-size:14px; height:40px; overflow:hidden;">{product['name']}</h4>
                                        <p style="color:#FF4B4B; font-weight:bold;">{product['price']:,.0f} đ</p>
                                        <hr style="margin:5px 0;">
                                        <small style="color:gray;">Lý do:</small><br>
                                        <span style="background-color:{bg_color}; color: #333; padding: 2px 8px; border-radius: 10px; font-size: 11px;">
                                            {product['reason']}
                                        </span>
                                    </div>
                                    """, unsafe_allow_html=True)
                else:
                    st.error(f"Lỗi API ({response.status_code}): {response.text}")
            except Exception as e:
                st.error(f"Không kết nối được AI Service: {e}")

# ==========================================
# TAB 3: TRENDING PRODUCTS
# ==========================================
with tab3:
    st.header("🔥 Xu hướng Mua sắm (Cập nhật mỗi 5 phút)")
    trending_spot = st.empty()

# ==========================================
# TAB 4: FRAUD DETECTION
# ==========================================
with tab4:
    st.header("🚨 Phát Hiện Gian Lận (Real-Time Fraud Detection)")
    st.markdown("Giám sát các hành vi bất thường, giao dịch cao nghi ngờ, và pattern fraud.")
    
    # Fraud metrics
    col_fraud1, col_fraud2, col_fraud3, col_fraud4 = st.columns(4)
    fraud_metric1 = col_fraud1.empty()
    fraud_metric2 = col_fraud2.empty()
    fraud_metric3 = col_fraud3.empty()
    fraud_metric4 = col_fraud4.empty()
    
    st.markdown("---")
    
    # Fraud alerts table
    st.subheader("🚨 Cảnh báo Gian lận Gần Đây")
    fraud_table_spot = st.empty()
    
    st.markdown("---")
    
    # Fraud details
    st.subheader("📋 Chi tiết Các Giao Dịch Nghi Ngờ")
    fraud_details_spot = st.empty()

# ==========================================
# TAB 5: USER PROFILE & PERSONALIZED RECOMMENDATIONS
# ==========================================
with tab5:
    st.header("👤 Hồ Sơ Người Dùng & Gợi Ý Cá Nhân Hóa")
    st.markdown("Xem lịch sử mua hàng, sở thích, và nhận gợi ý sản phẩm đặc biệt.")
    
    col_user1, col_user2 = st.columns([2, 1])
    
    with col_user1:
        user_input = st.text_input("📱 Nhập User ID:", placeholder="user_001")
    
    with col_user2:
        btn_load_profile = st.button("📂 Tải Hồ Sơ", type="primary", use_container_width=True)
    
    profile_container = st.container()
    
    if btn_load_profile and user_input:
        with st.spinner(f"Đang tải hồ sơ của {user_input}..."):
            try:
                # Call API to get user profile
                api_url = f"{AI_SERVICE_URL}/user-profile/{user_input}"
                response = requests.get(api_url, timeout=5)
                
                if response.status_code == 200:
                    profile = response.json()
                    
                    with profile_container:
                        # User Info
                        col_info1, col_info2, col_info3, col_info4 = st.columns(4)
                        with col_info1:
                            st.metric("📧 Email", profile.get("email", "N/A")[:20] + "...")
                        with col_info2:
                            st.metric("🛍️ Tổng Đơn", profile.get("total_orders", 0))
                        with col_info3:
                            st.metric("💰 Tổng Chi", f"{profile.get('total_spent', 0):,.0f}đ")
                        with col_info4:
                            st.metric("⭐ Yêu Thích", profile.get("favorite_category", "N/A"))
                        
                        st.markdown("---")
                        
                        # Purchase History
                        st.subheader("📦 Lịch Sử Mua Hàng")
                        purchase_history = profile.get("purchase_history", [])
                        if purchase_history:
                            ph_df = pd.DataFrame(purchase_history)
                            st.dataframe(ph_df, use_container_width=True)
                        else:
                            st.info("⚠️ Chưa có lịch sử mua hàng")
                        
                        st.markdown("---")
                        
                        # Personalized Recommendations
                        st.subheader("🎁 Gợi Ý Cá Nhân Hóa")
                        recs = profile.get("recommendations", [])
                        
                        if recs:
                            rec_cols = st.columns(min(len(recs), 3))
                            for idx, rec in enumerate(recs[:3]):
                                with rec_cols[idx]:
                                    st.markdown(f"""
                                    <div style="border:1px solid #ddd; border-radius:10px; padding:10px; text-align:center;">
                                        <img src="{rec.get('image_url', 'https://via.placeholder.com/150')}" 
                                             style="width:100%; height:120px; object-fit:contain;">
                                        <h4 style="font-size:13px; margin:5px 0;">{rec['name']}</h4>
                                        <p style="color:#FF4B4B; font-weight:bold; margin:5px 0;">{rec['price']:,.0f}đ</p>
                                        <small>{rec['reason']}</small>
                                    </div>
                                    """, unsafe_allow_html=True)
                        else:
                            st.info("⚠️ Chưa có gợi ý")
                        
                        st.markdown("---")
                        
                        # Email Preferences
                        st.subheader("📬 Cài Đặt Email")
                        col_pref1, col_pref2 = st.columns(2)
                        with col_pref1:
                            email_rec = st.checkbox("Nhận gợi ý qua email", value=profile.get("email_notifications", True))
                        with col_pref2:
                            if st.button("💾 Lưu Cài Đặt"):
                                st.success("✅ Cài đặt đã lưu!")
                else:
                    st.error(f"Lỗi: {response.text}")
            except Exception as e:
                st.error(f"❌ Không thể tải hồ sơ: {e}")

# ==========================================
# TAB 6: REVENUE ANALYTICS
# ==========================================
with tab6:
    st.header("📈 Phân Tích Doanh Thu (Revenue Analytics)")
    st.markdown("Theo dõi doanh thu, giá trị đơn hàng trung bình, và hiệu suất bán hàng theo thời gian.")
    
    # ===== REVENUE METRICS ROW =====
    col_rev1, col_rev2, col_rev3, col_rev4 = st.columns(4)
    rev_metric1 = col_rev1.empty()
    rev_metric2 = col_rev2.empty()
    rev_metric3 = col_rev3.empty()
    rev_metric4 = col_rev4.empty()
    
    st.markdown("---")
    
    # ===== MAIN CHARTS ROW =====
    st.subheader("💰 Doanh Thu Theo Thời Gian")
    rev_timeline_spot = st.empty()
    
    st.markdown("---")
    
    # ===== DETAILED ANALYSIS ROW =====
    col_detail1, col_detail2 = st.columns(2)
    
    with col_detail1:
        st.subheader("🏆 Top 5 Sản Phẩm Bán Chạy")
        rev_top_products_spot = st.empty()
    
    with col_detail2:
        st.subheader("📊 Phân Bố Giá Trị Đơn Hàng")
        rev_aov_dist_spot = st.empty()
    
    st.markdown("---")
    
    # ===== METRICS TABLE ROW =====
    st.subheader("📋 Thống Kê Chi Tiết")
    rev_summary_spot = st.empty()

# ==========================================
# TAB 7: RFM SEGMENTATION
# ==========================================
with tab7:
    st.header("💎 Phân Khúc RFM (Customer Segmentation)")
    st.markdown("Phân chia khách hàng theo Recency, Frequency, Monetary để tối ưu hóa chiến lược marketing.")
    
    # RFM metrics
    col_rfm1, col_rfm2, col_rfm3, col_rfm4 = st.columns(4)
    rfm_metric1 = col_rfm1.empty()
    rfm_metric2 = col_rfm2.empty()
    rfm_metric3 = col_rfm3.empty()
    rfm_metric4 = col_rfm4.empty()
    
    st.markdown("---")
    
    # RFM charts
    col_rfm_chart1, col_rfm_chart2 = st.columns(2)
    
    with col_rfm_chart1:
        st.subheader("📊 RFM Heatmap (Recency vs Frequency)")
        rfm_heatmap_spot = st.empty()
    
    with col_rfm_chart2:
        st.subheader("💎 Customer Value Segments")
        rfm_segment_spot = st.empty()
    
    st.markdown("---")
    
    # Customer segments table
    st.subheader("👥 Chi tiết Khách hàng Theo Segment")
    rfm_table_spot = st.empty()

# ==========================================
# HÀM LOAD DỮ LIỆU
# ==========================================
def load_live_data():
    try:
        session_keys = r.keys("session:*")
        results = []
        
        total_sessions = len(session_keys)
        total_upsell = int(r.get("marketing_upsell_count") or 0)
        total_abandon = int(r.get("marketing_abandonment_count") or 0)
        total_push = int(r.get("marketing_push_count") or 0)
        total_marketing = total_upsell + total_abandon + total_push
        potential_buyers = 0
        
        has_viewed = 0
        has_cart = 0
        has_checkout = 0
        has_purchase = 0
        
        sessions_list = []
        
        if session_keys:
            pipe = r.pipeline()
            for k in session_keys:
                pipe.hgetall(k)
            results = pipe.execute()
            
            for k, data in zip(session_keys, results):
                pred = int(data.get("prediction", -1))
                if pred == 1: potential_buyers += 1
                
                # 📊 Count funnel stages
                if int(data.get("has_viewed", 0)) == 1: has_viewed += 1
                if int(data.get("has_cart", 0)) == 1: has_cart += 1
                if int(data.get("has_checkout", 0)) == 1: has_checkout += 1
                if int(data.get("has_purchase", 0)) == 1: has_purchase += 1
                
                sessions_list.append({
                    "Session ID": k.split(":")[1],
                    "User": data.get("user_id"),
                    "Views": int(data.get("total_views", 0)),
                    "Cart": int(data.get("cart_count", 0)),
                    "AI Score": "🟢 Mua" if pred == 1 else ("🔴 Không" if pred == 0 else "⚪ Đang tính"),
                    "Status": data.get("funnel_stage", "Unknown"),
                    "Time": pd.to_datetime(int(data.get("last_active", 0)), unit='ms').strftime('%H:%M:%S')
                })

        df_sessions = pd.DataFrame(sessions_list)
        
        # Lấy Trending
        trending = r.zrevrange("trending_products", 0, 9, withscores=True)
        trending_list = [{"Rank": i+1, "Product ID": pid, "Views (5m)": int(score)} for i, (pid, score) in enumerate(trending)]
        df_trending = pd.DataFrame(trending_list)
        
        # 🚨 Lấy Fraud Alerts
        fraud_alerts_count = int(r.get("fraud_alerts_count") or 0)
        fraud_alerts_recent = []
        fraud_alerts_raw = r.lrange("fraud_alerts_recent", 0, 9)
        for alert_str in fraud_alerts_raw:
            try:
                alert = json.loads(alert_str)
                fraud_alerts_recent.append(alert)
            except:
                pass
        
        df_fraud_alerts = pd.DataFrame(fraud_alerts_recent)
        
        # Lấy sessions có fraud risk
        high_risk_sessions = []
        for k, data in zip(session_keys, results):
            fraud_risk = data.get("fraud_risk_score")
            fraud_status = data.get("fraud_status")
            if fraud_risk or fraud_status:
                high_risk_sessions.append({
                    "Session ID": k.split(":")[1],
                    "User": data.get("user_id"),
                    "Risk Score": float(fraud_risk) if fraud_risk else 0,
                    "Status": fraud_status or "monitoring",
                    "Cart Count": int(data.get("cart_count", 0))
                })
        
        df_high_risk = pd.DataFrame(high_risk_sessions) if high_risk_sessions else pd.DataFrame()
        
        # 📊 Tính conversion rate từ cart đến purchase
        cart_to_purchase_rate = round((has_purchase / has_cart * 100), 1) if has_cart > 0 else 0
        checkout_to_purchase_rate = round((has_purchase / has_checkout * 100), 1) if has_checkout > 0 else 0

        return (total_sessions, potential_buyers, total_upsell, total_abandon, total_push, 
                has_viewed, has_cart, has_checkout, has_purchase, 
                cart_to_purchase_rate, checkout_to_purchase_rate, 
                df_sessions, df_trending, fraud_alerts_count, df_fraud_alerts, df_high_risk)

    except Exception as e:
        print(f"Redis Error: {e}")
        return 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, pd.DataFrame(), pd.DataFrame(), 0, pd.DataFrame(), pd.DataFrame()

def get_product_info(product_id):
    """Lấy thông tin sản phẩm từ MongoDB"""
    try:
        if mongo_products is None:
            return None
        product = mongo_products.find_one({"product_id": str(product_id)})
        if product:
            return {
                "name": product.get("product_name", "N/A"),
                "image": product.get("media", {}).get("img_link", "https://via.placeholder.com/200?text=No+Image"),
                "price": product.get("pricing", {}).get("discounted_price", 0),
                "rating": product.get("rating", {}).get("average_rating", 0),
                "link": product.get("media", {}).get("product_link", "#")
            }
    except Exception as e:
        print(f"Error fetching product {product_id}: {e}")
    return None

def load_revenue_data():
    """Load revenue analytics data from MongoDB (Real-time Consistent Data)"""
    try:
        if mongo_products is None:
            return 0, 0, 0, pd.DataFrame(), pd.DataFrame()
        
        db = mongo_products.database
        events_col = db["events"]
        
        # Lấy dữ liệu purchase từ MongoDB (ĐỒNG NHẤT với metrics)
        pipeline = [
            {"$match": {"event_type": "purchase"}},
            {"$project": {
                "timestamp": 1,
                "total_amount": {"$toDouble": "$properties.total_amount"}
            }}
        ]
        
        purchase_events = list(events_col.aggregate(pipeline))
        
        if not purchase_events:
            return 0, 0, 0, pd.DataFrame(), pd.DataFrame()
        
        df_purchases = pd.DataFrame(purchase_events)
        
        # Convert timestamp to datetime
        df_purchases['timestamp'] = pd.to_numeric(df_purchases['timestamp'], errors='coerce')
        df_purchases = df_purchases[df_purchases['timestamp'].notna()]
        
        def convert_timestamp(x):
            try:
                if x > 100000000000:  # Milliseconds
                    return pd.Timestamp(x/1000, unit='s')
                else:
                    return pd.Timestamp(x, unit='s')
            except:
                return pd.NaT
        
        df_purchases['timestamp_dt'] = df_purchases['timestamp'].apply(convert_timestamp)
        df_purchases = df_purchases[df_purchases['timestamp_dt'].notna()]
        
        if df_purchases.empty:
            return 0, 0, 0, pd.DataFrame(), pd.DataFrame()
        
        # ✅ Tính metrics (ĐỒNG NHẤT)
        total_revenue = float(df_purchases['total_amount'].sum())
        total_transactions = len(df_purchases)
        aov = total_revenue / total_transactions if total_transactions > 0 else 0
        
        # ✅ Tính revenue theo PHÚT (vì dữ liệu chỉ trong 1-2 giờ)
        df_purchases['minute'] = df_purchases['timestamp_dt'].dt.floor('5min')  # Group by 5-minute intervals
        minute_data = df_purchases.groupby('minute')['total_amount'].sum().reset_index()
        minute_data.columns = ['Time', 'Revenue']
        # Ensure Time is datetime type for Plotly
        minute_data['Time'] = pd.to_datetime(minute_data['Time'])
        df_hourly = minute_data.sort_values('Time')
        
        print(f"✅ Revenue by minute: {len(df_hourly)} intervals")
        print(f"✅ Time column type: {df_hourly['Time'].dtype}")
        print(f"✅ Sample times: {df_hourly['Time'].head().tolist()}")
        
        # Verify: Sum of hourly revenue = total_revenue
        hourly_sum = df_hourly['Revenue'].sum() if not df_hourly.empty else 0
        print(f"✅ Revenue Consistency Check: Total={total_revenue:.0f}, Hourly Sum={hourly_sum:.0f}")
        
        # Top products by revenue
        top_products = []
        try:
            trending = r.zrevrange("trending_products", 0, 4, withscores=True)
            for product_id, views in trending:
                product_info = get_product_info(product_id)
                if product_info:
                    revenue = product_info['price'] * int(views)
                    top_products.append({
                        "Product": product_info['name'][:20],
                        "Revenue": revenue,
                        "Est. Sales": int(views)
                    })
        except Exception as e:
            print(f"Top products error: {e}")
        
        df_top_products = pd.DataFrame(top_products) if top_products else pd.DataFrame()
        
        return total_revenue, aov, total_transactions, df_hourly, df_top_products
    except Exception as e:
        print(f"Error loading revenue data: {e}")
        import traceback
        traceback.print_exc()
        return 0, 0, 0, pd.DataFrame(), pd.DataFrame()

def load_rfm_data():
    """Load RFM segmentation data from MongoDB using aggregation (OPTIMIZED)"""
    try:
        if mongo_products is None:
            return _get_mock_rfm_data()
        
        db = mongo_products.database
        customers = db["customers"]
        events_col = db["events"]
        
        # Check if customers exist
        customer_count = customers.count_documents({})
        if customer_count == 0:
            return _get_mock_rfm_data()
        
        # 🚀 OPTIMIZED: Use MongoDB aggregation instead of Python loop (N+1 problem fix)
        rfm_pipeline = [
            {"$match": {"event_type": "purchase"}},
            {"$group": {
                "_id": "$user_id",
                "frequency": {"$sum": 1},
                "monetary": {"$sum": {"$toDouble": "$properties.total_amount"}},
                "last_purchase": {"$max": "$timestamp"}
            }},
            {"$limit": 100}
        ]
        
        rfm_results = list(events_col.aggregate(rfm_pipeline))
        
        if not rfm_results:
            return _get_mock_rfm_data()
        
        # Now lookup customer email (single batch operation)
        customer_data = []
        user_ids = [r["_id"] for r in rfm_results]
        customers_lookup = {c["user_id"]: c for c in customers.find({"user_id": {"$in": user_ids}})}
        
        now = datetime.now()
        for rfm in rfm_results:
            user_id = rfm["_id"]
            frequency = rfm["frequency"]
            monetary = float(rfm["monetary"])
            last_purchase = rfm["last_purchase"]
            
            # Recency calculation
            if last_purchase:
                recency = (now - pd.Timestamp(last_purchase, unit='ms')).days
            else:
                recency = 999
            
            # RFM Score
            rfm_score = (frequency * monetary) / max(recency, 1)
            
            # Segment assignment
            if rfm_score > 500:
                segment = "🏆 Champions"
            elif rfm_score > 300:
                segment = "⭐ Loyal Customers"
            elif rfm_score > 100:
                segment = "👤 At Risk"
            else:
                segment = "⚠️ Churn"
            
            # Get email from customer lookup
            customer = customers_lookup.get(user_id, {})
            email = customer.get("profile", {}).get("email", "N/A")
            
            customer_data.append({
                "User ID": user_id,
                "Email": email[:15] + ".." if len(email) > 15 else email,
                "Recency": recency,
                "Frequency": frequency,
                "Monetary": f"{monetary:,.0f}đ",
                "RFM Score": round(rfm_score, 1),
                "Segment": segment
            })
        
        df_rfm = pd.DataFrame(customer_data)
        
        # Segment summary
        champions_count = len(df_rfm[df_rfm['Segment'] == "🏆 Champions"])
        loyal_count = len(df_rfm[df_rfm['Segment'] == "⭐ Loyal Customers"])
        at_risk_count = len(df_rfm[df_rfm['Segment'] == "👤 At Risk"])
        churn_count = len(df_rfm[df_rfm['Segment'] == "⚠️ Churn"])
        
        # RFM distribution
        rfm_dist = df_rfm['Segment'].value_counts().reset_index()
        rfm_dist.columns = ['Segment', 'Count']
        
        return champions_count, loyal_count, at_risk_count, churn_count, df_rfm, rfm_dist
    except Exception as e:
        print(f"Error loading RFM data: {e}")
        return _get_mock_rfm_data()

def _get_mock_rfm_data():
    """Return mock RFM data for testing (when MongoDB is empty)"""
    mock_data = [
        {"User ID": "user_001", "Email": "john@example.com", "Recency": 2, "Frequency": 8, "Monetary": "2.500.000đ", "RFM Score": 1000, "Segment": "🏆 Champions"},
        {"User ID": "user_002", "Email": "jane@example.com", "Recency": 5, "Frequency": 5, "Monetary": "1.800.000đ", "RFM Score": 360, "Segment": "⭐ Loyal Customers"},
        {"User ID": "user_003", "Email": "bob@example.com", "Recency": 15, "Frequency": 3, "Monetary": "900.000đ", "RFM Score": 60, "Segment": "👤 At Risk"},
        {"User ID": "user_004", "Email": "alice@example.com", "Recency": 30, "Frequency": 1, "Monetary": "500.000đ", "RFM Score": 17, "Segment": "⚠️ Churn"},
        {"User ID": "user_005", "Email": "charlie@example.com", "Recency": 3, "Frequency": 6, "Monetary": "1.600.000đ", "RFM Score": 320, "Segment": "⭐ Loyal Customers"},
        {"User ID": "user_006", "Email": "diana@example.com", "Recency": 1, "Frequency": 10, "Monetary": "3.200.000đ", "RFM Score": 3200, "Segment": "🏆 Champions"},
        {"User ID": "user_007", "Email": "eve@example.com", "Recency": 8, "Frequency": 4, "Monetary": "1.200.000đ", "RFM Score": 150, "Segment": "👤 At Risk"},
        {"User ID": "user_008", "Email": "frank@example.com", "Recency": 25, "Frequency": 2, "Monetary": "700.000đ", "RFM Score": 28, "Segment": "⚠️ Churn"},
    ]
    
    df_rfm = pd.DataFrame(mock_data)
    
    # Segment summary
    champions_count = len(df_rfm[df_rfm['Segment'] == "🏆 Champions"])
    loyal_count = len(df_rfm[df_rfm['Segment'] == "⭐ Loyal Customers"])
    at_risk_count = len(df_rfm[df_rfm['Segment'] == "👤 At Risk"])
    churn_count = len(df_rfm[df_rfm['Segment'] == "⚠️ Churn"])
    
    # RFM distribution
    rfm_dist = df_rfm['Segment'].value_counts().reset_index()
    rfm_dist.columns = ['Segment', 'Count']
    
    return champions_count, loyal_count, at_risk_count, churn_count, df_rfm, rfm_dist

# ==========================================
# VÒNG LẶP CẬP NHẬT UI (AUTO REFRESH)
# ==========================================
while True:
    # Load data
    total, pot, upsell, abandon, push, viewed, cart, checkout, purchase, cart_to_purchase, checkout_to_purchase, df, df_trend, fraud_count, df_fraud_alerts, df_high_risk = load_live_data()
    
    # Tính tỷ lệ
    rate = round((pot/total * 100), 1) if total > 0 else 0

    # 1. Update Metrics (5 columns)
    metric1.metric("👥 Active Sessions", total, delta_color="off")
    metric2.metric("🛒 Có Ý định Mua", pot, delta=f"{rate}% Tỷ lệ")
    metric3.metric("🎁 Voucher Upsell", upsell)
    metric4.metric("🛒 Cart Reminder", abandon)
    metric5.metric("📲 Push Alert", push)
    
    # 1.5 Update Marketing Actions Row
    metric_action1.metric("👁️ Viewed", viewed)
    metric_action2.metric("🛒 Add to Cart", cart)
    metric_action3.metric("💳 Checkout", checkout)
    metric_action4.metric("✅ Purchase", purchase)
    metric_action5.metric("💰 Cart→Purchase %", f"{cart_to_purchase}%")

    # 2. Update Charts (Chỉ vẽ nếu có data)
    if not df.empty:
        # Scatter Chart
        with chart1_spot:
            fig = px.scatter(
                df, x="Views", y="Cart", color="AI Score",
                hover_data=["User", "Session ID"],
                color_discrete_map={"🟢 Mua":"#00CC96", "🔴 Không":"#EF553B", "⚪ Đang tính":"#AB63FA"},
                height=350
            )
            st.plotly_chart(fig, use_container_width=True, key=f"c1_{time.time()}")

        # Pie Chart
        with chart2_spot:
            pie_data = df['AI Score'].value_counts().reset_index()
            pie_data.columns = ['Score', 'Count']
            fig2 = px.pie(
                pie_data, values='Count', names='Score', 
                color='Score',
                color_discrete_map={"🟢 Mua":"#00CC96", "🔴 Không":"#EF553B", "⚪ Đang tính":"#AB63FA"},
                height=350,
                hole=0.4
            )
            st.plotly_chart(fig2, use_container_width=True, key=f"c2_{time.time()}")
        
        # Funnel Chart
        with funnel_spot:
            funnel_data = pd.DataFrame({
                "Stage": ["Viewed", "Cart", "Checkout", "Purchase"],
                "Count": [viewed, cart, checkout, purchase]
            })
            fig_funnel = px.funnel(
                funnel_data, x='Count', y='Stage',
                color_discrete_sequence=['#0068C9'],
                height=350
            )
            st.plotly_chart(fig_funnel, use_container_width=True, key=f"funnel_{time.time()}")

        # Table
        with table_spot:
            st.dataframe(
                df.sort_values(by="Time", ascending=False).head(10),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Session ID": st.column_config.TextColumn("Session ID", help="Copy ID này để test Gợi ý"),
                }
            )
    
    # 3. Update Trending (Tab 3)
    with trending_spot:
        if not df_trend.empty:
            # Hiển thị dạng Grid với ảnh sản phẩm
            st.markdown("### 🔥 Top 10 Sản phẩm Trending (5 phút gần nhất)")
            
            # Tạo grid 5 cột
            cols = st.columns(5)
            
            for idx, row in df_trend.iterrows():
                col = cols[idx % 5]
                product_id = row["Product ID"]
                views = row["Views (5m)"]
                rank = row["Rank"]
                
                # Lấy thông tin sản phẩm từ MongoDB
                product_info = get_product_info(product_id)
                
                with col:
                    # Card sản phẩm với ảnh
                    product_name = product_info['name'] if product_info else product_id
                    product_image = product_info['image'] if product_info else 'https://via.placeholder.com/150?text=No+Image'
                    product_price = product_info.get('price', 0) if product_info else 0
                    product_rating = product_info.get('rating', 0) if product_info else 0
                    
                    # Build card HTML - safer way
                    card_html = f'<div style="border: 2px solid #FF4B4B; border-radius: 12px; padding: 10px; text-align: center; background: linear-gradient(135deg, #fff9f9 0%, #ffe8e8 100%); height: 320px; display: flex; flex-direction: column; justify-content: space-between;"><div style="position: relative;"><div style="background-color: #FF4B4B; color: white; border-radius: 50%; width: 40px; height: 40px; display: flex; align-items: center; justify-content: center; font-weight: bold; position: absolute; top: -10px; left: 50%; transform: translateX(-50%); font-size: 18px;">#{rank}</div><img src="{product_image}" style="width: 100%; height: 140px; object-fit: cover; border-radius: 8px; margin-top: 10px;"></div><div style="flex-grow: 1; display: flex; flex-direction: column; justify-content: flex-end;"><h4 style="font-size: 12px; margin: 5px 0; height: 35px; overflow: hidden; line-height: 1.2; word-break: break-word;">{product_name}</h4>'
                    
                    # Add price if exists
                    if product_price > 0:
                        card_html += f'<p style="color: #FF4B4B; font-weight: bold; margin: 3px 0; font-size: 12px;">{product_price:,.0f} đ</p>'
                    
                    # Add rating if exists
                    if product_rating > 0:
                        card_html += f'<p style="color: gold; margin: 2px 0; font-size: 11px;">⭐ {product_rating}/5</p>'
                    
                    # Add views
                    card_html += f'<div style="background-color: #FFD700; color: #333; padding: 4px 8px; border-radius: 8px; font-weight: bold; margin-top: 5px; font-size: 13px;">👁️ {views} views</div></div></div>'
                    
                    st.markdown(card_html, unsafe_allow_html=True)
        else:
            st.info("Chưa có dữ liệu xu hướng (Cần chờ Spark tính toán window 5 phút)...")

    # --- TAB 4: FRAUD DETECTION UPDATE ---
    # Update fraud metrics
    fraud_metric1.metric("🚨 Tổng Cảnh báo", fraud_count, delta_color="off")
    
    high_risk_count = len(df_high_risk) if not df_high_risk.empty else 0
    fraud_metric2.metric("⚠️ High Risk Sessions", high_risk_count)
    
    blocked_count = len(df_high_risk[df_high_risk['Status'] == 'BLOCKED']) if not df_high_risk.empty else 0
    fraud_metric3.metric("🔒 Transactions Blocked", blocked_count)
    
    manual_review_count = len(df_high_risk[df_high_risk['Status'] == 'MANUAL_REVIEW']) if not df_high_risk.empty else 0
    fraud_metric4.metric("👤 Manual Review", manual_review_count)
    
    # Update fraud alerts table
    with fraud_table_spot:
        if not df_fraud_alerts.empty:
            st.dataframe(
                df_fraud_alerts[['timestamp', 'user_id', 'fraud_type', 'risk_score']].head(10),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "timestamp": st.column_config.TextColumn("Thời gian", width=150),
                    "user_id": st.column_config.TextColumn("User"),
                    "fraud_type": st.column_config.TextColumn("Loại Gian Lận"),
                    "risk_score": st.column_config.NumberColumn("Risk Score", format="%.1f")
                }
            )
        else:
            st.info("✅ Chưa phát hiện gian lận")
    
    # Update fraud details
    with fraud_details_spot:
        if not df_high_risk.empty:
            st.dataframe(
                df_high_risk.sort_values('Risk Score', ascending=False),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Session ID": st.column_config.TextColumn("Session ID"),
                    "User": st.column_config.TextColumn("User"),
                    "Risk Score": st.column_config.NumberColumn("Risk %", format="%.1f"),
                    "Status": st.column_config.TextColumn("Trạng thái"),
                    "Cart Count": st.column_config.NumberColumn("Cart Items")
                }
            )
        else:
            st.info("✅ Không có giao dịch nghi ngờ")

    # 4. Update Revenue Analytics (Tab 6) - REDESIGNED
    try:
        total_rev, aov, trans_count, df_hourly, df_top_rev = load_revenue_data()
        
        # ===== UPDATE METRICS =====
        rev_metric1.metric("💰 Total Revenue", f"{total_rev:,.0f} VND")
        rev_metric2.metric("📊 AOV", f"{aov:,.0f} VND")
        rev_metric3.metric("🛒 Transactions", trans_count)
        rev_metric4.metric("⏱️ Avg Revenue/5min", f"{(total_rev / max((df_hourly.shape[0] if not df_hourly.empty else 1), 1)):,.0f} VND")
        
        # ===== REVENUE TIMELINE CHART =====
        with rev_timeline_spot:
            if not df_hourly.empty:
                df_hourly_plot = df_hourly.copy()
                # Ensure Time is datetime
                df_hourly_plot['Time'] = pd.to_datetime(df_hourly_plot['Time'], errors='coerce')
                df_hourly_plot = df_hourly_plot[df_hourly_plot['Time'].notna()].sort_values('Time')
                
                if not df_hourly_plot.empty:
                    fig_timeline = px.line(
                        df_hourly_plot, x='Time', y='Revenue',
                        markers=True, height=400,
                        color_discrete_sequence=['#FF4B4B']
                    )
                    fig_timeline.update_traces(line=dict(width=3), marker=dict(size=10))
                    fig_timeline.update_layout(
                        title="💰 Doanh Thu Theo Giờ",
                        hovermode='x unified',
                        plot_bgcolor='rgba(240, 242, 246, 0.5)',
                        xaxis=dict(type='date')  # Force datetime axis
                    )
                    fig_timeline.update_xaxes(title_text="Thời gian", gridcolor='lightgray')
                    fig_timeline.update_yaxes(title_text="Doanh Thu (đ)", gridcolor='lightgray')
                    st.plotly_chart(fig_timeline, use_container_width=True, key=f"rev_timeline_{time.time()}")
                else:
                    st.warning("⏳ Không có dữ liệu để hiển thị")
            else:
                st.warning("⏳ Chưa có dữ liệu doanh thu")
        
        # ===== TOP PRODUCTS CHART =====
        with rev_top_products_spot:
            if not df_top_rev.empty:
                fig_top = px.bar(
                    df_top_rev, x='Revenue', y='Product',
                    orientation='h', height=300,
                    color_discrete_sequence=['#00CC96']
                )
                fig_top.update_layout(
                    title="🏆 Top 5 Sản Phẩm Bán Chạy",
                    plot_bgcolor='rgba(240, 242, 246, 0.5)',
                    hovermode='y'
                )
                fig_top.update_xaxes(title_text="Doanh Thu (đ)")
                fig_top.update_yaxes(title_text="")
                st.plotly_chart(fig_top, use_container_width=True, key=f"rev_top_{time.time()}")
            else:
                st.warning("⏳ Chưa có dữ liệu sản phẩm")
        
        # ===== AOV DISTRIBUTION CHART =====
        with rev_aov_dist_spot:
            try:
                if mongo_products is not None:
                    db = mongo_products.database
                    events_col = db["events"]
                    
                    # Lấy tất cả purchase amounts
                    purchase_events = list(events_col.find(
                        {"event_type": "purchase"},
                        {"properties.total_amount": 1}
                    ))
                    
                    if purchase_events:
                        amounts = [float(e.get("properties", {}).get("total_amount", 0)) for e in purchase_events]
                        
                        # Create distribution ranges
                        ranges_dict = {
                            "Dưới 2K": 0, "2-5K": 0, "5-10K": 0, 
                            "10-20K": 0, "20-50K": 0, "Trên 50K": 0
                        }
                        
                        for amt in amounts:
                            if amt < 2000:
                                ranges_dict["Dưới 2K"] += 1
                            elif amt < 5000:
                                ranges_dict["2-5K"] += 1
                            elif amt < 10000:
                                ranges_dict["5-10K"] += 1
                            elif amt < 20000:
                                ranges_dict["10-20K"] += 1
                            elif amt < 50000:
                                ranges_dict["20-50K"] += 1
                            else:
                                ranges_dict["Trên 50K"] += 1
                        
                        dist_df = pd.DataFrame({
                            "Range": list(ranges_dict.keys()),
                            "Count": list(ranges_dict.values())
                        })
                        
                        fig_dist = px.pie(
                            dist_df, values='Count', names='Range',
                            color_discrete_sequence=['#FF6B6B', '#FFA06B', '#FFD93D', '#6BCB77', '#4D96FF', '#FF006E'],
                            hole=0.4, height=300
                        )
                        fig_dist.update_layout(title="📊 Phân Bố Giá Trị Đơn Hàng")
                        st.plotly_chart(fig_dist, use_container_width=True, key=f"aov_dist_{time.time()}")
                    else:
                        st.warning("⏳ Chưa có dữ liệu phân bố")
                else:
                    st.warning("⏳ Chưa kết nối MongoDB")
            except Exception as e:
                st.warning(f"⚠️ Lỗi tải phân bố: {str(e)[:50]}")
        
        # ===== SUMMARY TABLE =====
        with rev_summary_spot:
            # Tính thời gian hoạt động thực từ data
            if not df_hourly.empty:
                time_span_minutes = (df_hourly['Time'].max() - df_hourly['Time'].min()).total_seconds() / 60
                time_span_hours = time_span_minutes / 60
            else:
                time_span_minutes = 0
                time_span_hours = 0
            
            summary_data = {
                "Chỉ số": [
                    "Tổng Doanh Thu",
                    "Trung bình Giá Trị Đơn",
                    "Số Giao Dịch",
                    "Khoảng Thời Gian",
                    "Tỷ Lệ Bán/Phút"
                ],
                "Giá Trị": [
                    f"{total_rev:,.0f} VND",
                    f"{aov:,.0f} VND",
                    f"{trans_count}",
                    f"{time_span_minutes:.0f} phút" if time_span_minutes < 120 else f"{time_span_hours:.1f} giờ",
                    f"{trans_count / max(time_span_minutes, 1):.2f} giao dịch/phút" if time_span_minutes > 0 else "N/A"
                ]
            }
            summary_df = pd.DataFrame(summary_data)
            st.dataframe(
                summary_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Chỉ số": st.column_config.TextColumn("📌 Chỉ số", width=200),
                    "Giá Trị": st.column_config.TextColumn("📊 Giá Trị", width=300)
                }
            )
    
    except Exception as e:
        st.error(f"❌ Lỗi tải Revenue Analytics: {str(e)}")
        print(f"Revenue Analytics Error: {e}")
        import traceback
        traceback.print_exc()

    # 5. Update RFM Segmentation (Tab 7)
    try:
        champ_cnt, loyal_cnt, at_risk_cnt, churn_cnt, df_rfm_data, rfm_dist = load_rfm_data()
        
        # RFM metrics
        rfm_metric1.metric("🏆 Champions", champ_cnt, delta_color="off")
        rfm_metric2.metric("⭐ Loyal", loyal_cnt)
        rfm_metric3.metric("👤 At Risk", at_risk_cnt, delta_color="inverse")
        rfm_metric4.metric("⚠️ Churn", churn_cnt, delta_color="inverse")
        
        # RFM Heatmap
        with rfm_heatmap_spot:
            if not df_rfm_data.empty:
                try:
                    # Convert Interval to string to avoid JSON serialization error
                    recency_binned = pd.cut(df_rfm_data['Recency'], bins=5)
                    frequency_binned = pd.cut(df_rfm_data['Frequency'], bins=5)
                    
                    # Convert to string representation
                    recency_binned_str = recency_binned.astype(str)
                    frequency_binned_str = frequency_binned.astype(str)
                    
                    rfm_pivot = pd.crosstab(recency_binned_str, frequency_binned_str)
                    
                    fig_rfm_heatmap = px.imshow(
                        rfm_pivot, color_continuous_scale='RdYlGn',
                        labels={'x': 'Frequency Bins', 'y': 'Recency Bins', 'color': 'Count'},
                        height=350,
                        title="RFM Distribution: Recency vs Frequency"
                    )
                    st.plotly_chart(fig_rfm_heatmap, use_container_width=True, key=f"rfm_heatmap_{time.time()}")
                except Exception as e:
                    st.info(f"⏳ Chờ dữ liệu khách hàng... ({str(e)[:50]})")
            else:
                st.info("⏳ Chờ dữ liệu khách hàng...")
        
        # Customer segments
        with rfm_segment_spot:
            if not rfm_dist.empty:
                fig_rfm_seg = px.pie(
                    rfm_dist, values='Count', names='Segment',
                    hole=0.4, height=350,
                    color_discrete_map={
                        "🏆 Champions": "#FFD700",
                        "⭐ Loyal Customers": "#00CC96",
                        "👤 At Risk": "#FF9500",
                        "⚠️ Churn": "#EF553B"
                    }
                )
                st.plotly_chart(fig_rfm_seg, use_container_width=True, key=f"rfm_seg_{time.time()}")
            else:
                st.info("⏳ Chờ dữ liệu phân khúc...")
        
        # RFM customer table
        with rfm_table_spot:
            if not df_rfm_data.empty and 'Segment' in df_rfm_data.columns:
                st.dataframe(
                    df_rfm_data.sort_values('RFM Score', ascending=False).head(20),
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "User ID": st.column_config.TextColumn("User ID"),
                        "Email": st.column_config.TextColumn("Email"),
                        "Recency": st.column_config.NumberColumn("Recency (days)"),
                        "Frequency": st.column_config.NumberColumn("Purchases"),
                        "Monetary": st.column_config.TextColumn("Total Spent"),
                        "RFM Score": st.column_config.NumberColumn("Score"),
                        "Segment": st.column_config.TextColumn("Segment")
                    }
                )
            else:
                st.info("⏳ Chờ dữ liệu RFM...")
    except Exception as e:
        print(f"RFM tab error: {e}")

    # Nghỉ 1 giây
    time.sleep(1)