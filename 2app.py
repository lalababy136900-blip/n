import streamlit as st
import pandas as pd
import shioaji as sj
import time
from datetime import datetime
from collections import deque

st.set_page_config(page_title="微台指 永豐API即時監控", layout="wide")

# 1. 先在外部讀取 Secrets（避免快取內部讀取報錯）
API_KEY = st.secrets.get("SHIOAJI_API_KEY", "")
SECRET_KEY = st.secrets.get("SHIOAJI_SECRET_KEY", "")

# 初始化 Shioaji 連線
@st.cache_resource
def init_shioaji(api_key, secret_key):
    print("--- [Log] 準備初始化 Shioaji 物件 ---", flush=True)
    api = sj.Shioaji(simulation=False)
    
    print("--- [Log] 開始呼叫 api.login() ---", flush=True)
    try:
        # 進行登入
        api.login(api_key=api_key, secret_key=secret_key)
        print("--- [Log] api.login() 執行完成，登入成功！ ---", flush=True)
    except Exception as login_err:
        print(f"--- [Log] 登入發生例外錯誤: {login_err} ---", flush=True)
        raise login_err
    
    # 用於儲存即時收到的 Tick 數據
    tick_buffer = deque(maxlen=50)

    # 註冊期貨即時 Tick 回呼函式
    @api.on_tick_fop_v1
    def quote_callback(exchange, tick):
        side = "外盤(買)" if tick.tick_type == 1 else ("內盤(賣)" if tick.tick_type == 2 else "中性")
        tick_buffer.appendleft({
            "時間": tick.datetime.strftime("%H:%M:%S"),
            "價格": float(tick.close),
            "單量": int(tick.volume),
            "內外盤": side
        })

    print("--- [Log] 準備取得微台指合約 ---", flush=True)
    contracts = api.Contracts.Futures.TMF
    contract = contracts[0]
    
    print(f"--- [Log] 準備訂閱合約: {contract.code} ---", flush=True)
    api.subscribe(contract, quote_type=sj.constant.QuoteType.Tick)
    print(f"--- [Log] 已成功訂閱合約: {contract.code} ---", flush=True)
    
    return api, tick_buffer, contract.code

# 側邊欄設定
st.sidebar.header("⚙️ 警示設定")
big_order_threshold = st.sidebar.number_input("大單警示門檻 (口數)", min_value=1, max_value=500, value=30, step=5)
st.sidebar.info(f"💡 單筆成交達 **{big_order_threshold} 口** 以上將觸發大單標記！")

st.title("🚨 微台指 (TMF) 永豐API即時盤差與大單監控")

# 檢查是否有填寫金鑰
if not API_KEY or not SECRET_KEY:
    st.error("❌ 找不到 API Key 或 Secret Key，請確認 Streamlit Cloud 的 Secrets 是否設定正確！")
    st.stop()

# 嘗試連線
try:
    api, tick_buffer, contract_code = init_shioaji(API_KEY, SECRET_KEY)
    st.sidebar.success(f"✅ 永豐 Shioaji API 連線成功 (合約: {contract_code})")
except Exception as e:
    st.error(f"❌ API 連線失敗或逾時：{e}")
    st.markdown("""
    > **💡 溫馨提醒：** 如果一直卡在轉圈或連線失敗，極大機率是因為 **Streamlit Cloud 的海外伺服器 IP 被永豐金 API 伺服器阻擋**。
    > 若要在雲端 24 小時執行，建議改用**台灣本地機房的 VPS (雲端主機)**，或是改用本機掛載執行。
    """)
    st.stop()

# 顯示即時明細區塊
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
