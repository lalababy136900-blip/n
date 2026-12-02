import streamlit as st
import pandas as pd
import shioaji as sj
import time
from datetime import datetime, timedelta
from collections import deque

st.set_page_config(page_title="微台指 永豐API即時監控與五檔分價", layout="wide")

API_KEY = st.secrets.get("SHIOAJI_API_KEY", "")
SECRET_KEY = st.secrets.get("SHIOAJI_SECRET_KEY", "")

@st.cache_resource
def init_shioaji(api_key, secret_key):
    api = sj.Shioaji(simulation=False)
    api.login(api_key=api_key, secret_key=secret_key)
    
    tick_buffer = deque(maxlen=500)
    
    # 擴充五檔與總量儲存結構
    bid_ask_data = {
        "bids_p": [], "bids_v": [], 
        "asks_p": [], "asks_v": [],
        "total_bid_vol": 0, "total_ask_vol": 0
    }

    # 註冊 Tick (成交明細) 回呼
    @api.on_tick_fop_v1()
    def quote_callback(tick):
        side = "外盤(買)" if tick.tick_type == 1 else "內盤(賣)"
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
        try:
            bid_ask_data["bids_p"] = list(quote.bid_price[:5])
            bid_ask_data["bids_v"] = list(quote.bid_volume[:5])
            bid_ask_data["asks_p"] = list(quote.ask_price[:5])
            bid_ask_data["asks_v"] = list(quote.ask_volume[:5])
            
            # 抓取總委買量與總委賣量
            bid_ask_data["total_bid_vol"] = getattr(quote, "total_bid_volume", sum(quote.bid_volume))
            bid_ask_data["total_ask_vol"] = getattr(quote, "total_ask_volume", sum(quote.ask_volume))
        except Exception:
            pass

    contract = api.contracts.get("TMFR1")
    if not contract:
        contract = api.Contracts.Futures.TMF[0]
        
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Tick)
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Quote)
    
    return api, tick_buffer, bid_ask_data, contract.code

st.sidebar.header("⚙️ 警示設定")
big_order_threshold = st.sidebar.number_input("大單警示門檻 (口數)", min_value=1, max_value=500, value=30, step=5)
st.sidebar.info(f"💡 單筆成交達 **{big_order_threshold} 口** 以上將觸發大單標記！")

st.title("🚨 微台指 (TMF) 即時五檔、盤差與內外盤分價監控")

if not API_KEY or not SECRET_KEY:
    st.error("❌ 找不到 API Key 或 Secret Key，請確認 Streamlit Cloud 的 Secrets 是否設定正確！")
    st.stop()

try:
    api, tick_buffer, bid_ask_data, contract_code = init_shioaji(API_KEY, SECRET_KEY)
    st.sidebar.success(f"✅ 連線成功 (合約: {contract_code})")
except Exception as e:
    st.error(f"❌ 初始化失敗：{e}")
    st.stop()

if len(tick_buffer) == 0:
    st.warning("⏳ 已連線，正在等待微台指即時成交與五檔資料推播中（非開盤時段無新行情）...")
else:
    df = pd.DataFrame(list(tick_buffer))
    
    # 1. 計算近 1 分鐘累積盤差
    latest_tick_time = df.iloc[0]["timestamp"]
    window_start_time = latest_tick_time - timedelta(seconds=60)
    df_1min = df[df["timestamp"] >= window_start_time]
    
    buy_vol_1min = df_1min[df_1min["內外盤"] == "外盤(買)"]["單量"].sum()
    sell_vol_1min = df_1min[df_1min["內外盤"] == "內盤(賣)"]["單量"].sum()
    net_diff_1min = buy_vol_1min - sell_vol_1min

    # 2. 計算全日累計內外盤與總盤差
    total_buy_vol = df[df["內外盤"] == "外盤(買)"]["單量"].sum()
    total_sell_vol = df[df["內外盤"] == "內盤(賣)"]["單量"].sum()
    total_net_diff = total_buy_vol - total_sell_vol

    latest = df.iloc[0]

    # 頂部核心指標卡
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("微台指最新成交價", f"{latest['價格']:,.0f}")
    col2.metric("近 1 分鐘盤差 (買-賣)", f"{net_diff_1min:+d} 口")
    col3.metric("累積總盤差 (外-內)", f"{total_net_diff:+d} 口", delta=f"外盤:{total_buy_vol} / 內盤:{total_sell_vol}")
    col4.metric("最新一筆成交", f"{latest['單量']} 口 ({latest['內外盤']})")

    # 左右雙欄版面：左側放五檔（含五檔總量），右側放分價統計
    col_left, col_right = st.columns(2)

    with col_left:
        tot_b = bid_ask_data["total_bid_vol"]
        tot_a = bid_ask_data["total_ask_vol"]
        st.subheader(f"📈 即時五檔盤口 (總委買: {tot_b} | 總委賣: {tot_a})")
        
        five_levels_data = []
        b_p, b_v = bid_ask_data["bids_p"], bid_ask_data["bids_v"]
        a_p, a_v = bid_ask_data["asks_p"], bid_ask_data["asks_v"]
        
        for i in range(5):
            bp = b_p[i] if i < len(b_p) and b_p[i] > 0 else 0
            bv = b_v[i] if i < len(b_v) else 0
            ap = a_p[i] if i < len(a_p) and a_p[i] > 0 else 0
            av = a_v[i] if i < len(a_v) else 0
            
            five_levels_data.append({
                "委買量": bv if bv > 0 else "-",
                "委買價": f"{bp:,.0f}" if bp > 0 else "-",
                "委賣價": f"{ap:,.0f}" if ap > 0 else "-",
                "委賣量": av if av > 0 else "-"
            })
        st.dataframe(pd.DataFrame(five_levels_data), use_container_width=True, hide_index=True)

    with col_right:
        st.subheader("📊 內外盤分價統計 (Price Volume)")
        
        price_group = df.groupby("價格").apply(
            lambda x: pd.Series({
                "外盤量(買)": x[x["內外盤"] == "外盤(買)"]["單量"].sum(),
                "內盤量(賣)": x[x["內外盤"] == "內盤(賣)"]["單量"].sum(),
                "總量": x["單量"].sum()
            })
        ).reset_index().sort_values(by="價格", ascending=False).head(10)
        
        st.dataframe(price_group, use_container_width=True, hide_index=True)

    # 即時成交明細區塊
    st.subheader(f"⚡ 即時成交明細 (大單門檻: {big_order_threshold}口)")

    def highlight_big_order(row):
        return ['background-color: rgba(255, 75, 75, 0.2)' if row['單量'] >= big_order_threshold else '' for _ in row]

    display_df = df[["時間", "價格", "單量", "內外盤"]].head(30)
    st.dataframe(
        display_df.style.apply(highlight_big_order, axis=1),
        use_container_width=True
    )

time.sleep(1)
st.rerun()
