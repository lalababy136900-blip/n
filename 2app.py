import streamlit as st
import pandas as pd
import shioaji as sj
import time
from datetime import datetime, timedelta
from collections import deque

st.set_page_config(page_title="微台指 永豐API即時監控與五檔", layout="wide")

# 1. 在外部安全讀取 Secrets
API_KEY = st.secrets.get("SHIOAJI_API_KEY", "")
SECRET_KEY = st.secrets.get("SHIOAJI_SECRET_KEY", "")

# 初始化 Shioaji 連線、訂閱 Tick 與 Quote（五檔）
@st.cache_resource
def init_shioaji(api_key, secret_key):
    print("--- [Log 1] 準備初始化 Shioaji 物件 ---", flush=True)
    api = sj.Shioaji(simulation=False)
    
    print("--- [Log 2] 準備登入 ---", flush=True)
    api.login(api_key=api_key, secret_key=secret_key)
    print("--- [Log 3] 登入成功 ---", flush=True)
    
    tick_buffer = deque(maxlen=200)
    
    # 用於儲存最新五檔資料的字典 (全域或容器內共用)
    bid_ask_data = {"bids": [], "asks": []}

    # 註冊 Tick (成交明細) 回呼
    @api.on_tick_fop_v1()
    def quote_callback(tick):
        side = "外盤(買)" if tick.tick_type == 1 else ("內盤(賣)" if tick.tick_type == 2 else "中性")
        tick_buffer.appendleft({
            "timestamp": tick.datetime,
            "時間": tick.datetime.strftime("%H:%M:%S"),
            "價格": float(tick.close),
            "單量": int(tick.volume),
            "內外盤": side
        })

    # 註冊 Quote (委託五檔報價) 回呼
    @api.on_quote_fop_v1()
    def fop_quote_callback(exchange, quote):
        # 抓取最佳五檔買價/賣價與數量
        # quote 物件通常包含 bid_price, bid_volume, ask_price, ask_volume 等陣列
        try:
            bids = [{"價格": p, "量": v} for p, v in zip(quote.bid_price[:5], quote.bid_volume[:5]) if p > 0]
            asks = [{"價格": p, "量": v} for p, v in zip(quote.ask_price[:5], quote.ask_volume[:5]) if p > 0]
            bid_ask_data["bids"] = bids
            bid_ask_data["asks"] = asks
        except Exception as e:
            pass

    print("--- [Log 4] 取得微台指合約 ---", flush=True)
    contract = api.contracts.get("TMFR1")
    if not contract:
        contract = api.Contracts.Futures.TMF[0]
        
    print(f"--- [Log 5] 訂閱合約: {contract.code} ---", flush=True)
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Tick)
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Quote) # 同步訂閱五檔報價
    
    return api, tick_buffer, bid_ask_data, contract.code

st.sidebar.header("⚙️ 警示設定")
big_order_threshold = st.sidebar.number_input("大單警示門檻 (口數)", min_value=1, max_value=500, value=30, step=5)
st.sidebar.info(f"💡 單筆成交達 **{big_order_threshold} 口** 以上將觸發大單標記！")

st.title("🚨 微台指 (TMF) 永豐API即時盤差、五檔與大單監控")

if not API_KEY or not SECRET_KEY:
    st.error("❌ 找不到 API Key 或 Secret Key，請確認 Streamlit Cloud 的 Secrets 是否設定正確！")
    st.stop()

try:
    api, tick_buffer, bid_ask_data, contract_code = init_shioaji(API_KEY, SECRET_KEY)
    st.sidebar.success(f"✅ 連線成功 (合約: {contract_code})")
except Exception as e:
    st.error(f"❌ 初始化失敗：{e}")
    st.stop()

# 排版區塊：上方顯示指標卡與即時五檔，下方顯示成交明細
if len(tick_buffer) == 0:
    st.warning("⏳ 已連線，正在等待微台指即時成交與五檔資料推播中（非開盤時段無新行情）...")
else:
    df = pd.DataFrame(list(tick_buffer))
    
    # 計算近 1 分鐘累積盤差
    latest_tick_time = df.iloc[0]["timestamp"]
    window_start_time = latest_tick_time - timedelta(seconds=60)
    df_1min = df[df["timestamp"] >= window_start_time]
    
    buy_vol_1min = df_1min[df_1min["內外盤"] == "外盤(買)"]["單量"].sum()
    sell_vol_1min = df_1min[df_1min["內外盤"] == "內盤(賣)"]["單量"].sum()
    net_diff_1min = buy_vol_1min - sell_vol_1min

    latest = df.iloc[0]

    # 頂部指標卡
    col1, col2, col3 = st.columns(3)
    col1.metric("微台指最新成交價", f"{latest['價格']:,.0f}")
    col2.metric("近 1 分鐘累積盤差 (買-賣)", f"{net_diff_1min:+d} 口")
    col3.metric("最新一筆成交", f"{latest['單量']} 口 ({latest['內外盤']})")

    # ==========================================
    # 📊 顯示即時五檔買賣價量 (Best Bid/Ask 5)
    # ==========================================
    st.subheader("📈 微台指即時五檔報價")
