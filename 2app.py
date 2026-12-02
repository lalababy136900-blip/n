import streamlit as st
import pandas as pd
import shioaji as sj
import time
from datetime import datetime
from collections import deque

st.set_page_config(page_title="微台指 永豐API即時監控", layout="wide")

@st.cache_resource
def init_shioaji():
    print("Point 1: 準備初始化 Shioaji 物件", flush=True)
    api = sj.Shioaji(simulation=False)
    
    api_key = st.secrets["SHIOAJI_API_KEY"]
    secret_key = st.secrets["SHIOAJI_SECRET_KEY"]

    print("Point 2: 開始呼叫 api.login()", flush=True)
    api.login(api_key=api_key, secret_key=secret_key)
    print("Point 3: api.login() 成功返回", flush=True)
    
    tick_buffer = deque(maxlen=50)

    # 1. 修正一：裝飾器需加括號
    # 2. 修正二：1.7+ 的 callback 僅接收 tick 單一參數
    @api.on_tick_fop_v1()
    def quote_callback(tick):
        print(f"Point 6-CB: 收到 Tick -> 價格: {tick.close}, 數量: {tick.volume}", flush=True)
        side = "外盤(買)" if tick.tick_type == 1 else ("內盤(賣)" if tick.tick_type == 2 else "中性")
        tick_buffer.appendleft({
            "時間": tick.datetime.strftime("%H:%M:%S"),
            "價格": float(tick.close),
            "單量": int(tick.volume),
            "內外盤": side
        })

    print("Point 4: 準備取得微台指合約", flush=True)
    # 3. 修正三：改用 api.contracts.get() 取得合約
    contract = api.contracts.get("TMFR1")
    if not contract:
        # 如果直接用代碼抓不到，退回從清單取得
        contract = api.Contracts.Futures.TMF[0]
        
    print(f"Point 5: 成功取得合約代碼: {contract.code}，準備訂閱", flush=True)
    
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Tick)
    print("Point 6: 訂閱完成，初始化流程全部結束", flush=True)
    
    return api, tick_buffer, contract.code

st.sidebar.header("⚙️ 警示設定")
big_order_threshold = st.sidebar.number_input("大單警示門檻 (口數)", min_value=1, max_value=500, value=30, step=5)
st.sidebar.info(f"💡 單筆成交達 **{big_order_threshold} 口** 以上將觸發大單標記！")

st.title("🚨 微台指 (TMF) 永豐API即時盤差與大單監控")

try:
    api, tick_buffer, contract_code = init_shioaji()
    st.sidebar.success(f"✅ 永豐 Shioaji API 連線成功 (合約: {contract_code})")
except Exception as e:
    st.error(f"❌ API 連線失敗或逾時：{e}")
    st.stop()

if len(tick_buffer) == 0:
    st.warning("⏳ 已連線，正在等待微台指即時成交 Tick 推播中（非開盤時段無新成交）...")
else:
    df = pd.DataFrame(list(tick_buffer))
    latest = df.iloc[0]

    buy_vol = df[df["內外盤"] == "外盤(買)"]["單量"].sum()
    sell_vol = df[df["內外盤"] == "內盤(賣)"]["單量"].sum()
    net_diff = buy_vol - sell_vol

    col1, col2, col3 = st.columns(3)
    col1.metric("微台指最新成交價", f"{latest['價格']:,.0f}")
    col2.metric("近期累積盤差 (買-賣)", f"{net_diff:+d} 口")
    col3.metric("最新一筆成交", f"{latest['單量']} 口 ({latest['內外盤']})")

    st.subheader(f"⚡ 即時成交明細 (大單門檻: {big_order_threshold}口)")

    def highlight_big_order(row):
        return ['background-color: rgba(255, 75, 75, 0.2)' if row['單量'] >= big_order_threshold else '' for _ in row]

    st.dataframe(
        df.style.apply(highlight_big_order, axis=1),
        use_container_width=True
    )

time.sleep(1)
st.rerun()
