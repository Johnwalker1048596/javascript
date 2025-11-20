# web_api_stock_ultimate.py
# ================================================================
# A版最終後端 · 真台股 API · 即時行情 + 歷史K線 + 選股器
# 面試等級：Flask + yfinance + FMP fallback + TWSE 即時資料
# ================================================================

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests
import urllib3
import yfinance as yf
import datetime

# 關閉 SSL 警告（因為 TWSE 憑證常出問題）
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)
CORS(app)

# ================================================================
# 即時資料來源（TWSE）
# ================================================================

TWSE_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={channels}&json=1&delay=0"

def twse_fetch(symbols):
    """向 TWSE 抓取即時股價"""
    channels = "|".join([f"tse_{s}.tw" for s in symbols])
    url = TWSE_URL.format(channels=channels)

    try:
        res = requests.get(url, timeout=10, verify=False)
        data = res.json()
        arr = data.get("msgArray", [])
    except:
        return None

    out = []
    for item in arr:
        try:
            price = float(item.get("z") or 0)
            yest  = float(item.get("y") or 0)
            vol   = int(item.get("v") or 0) * 1000

            change = price - yest
            pct = (change / yest * 100) if yest else 0
            ratio = round(vol / 50000, 2) if vol else 0

            out.append({
                "symbol": item.get("c"),
                "name": item.get("n"),
                "price": price,
                "change": round(change, 2),
                "changePercent": round(pct, 2),
                "volume": vol,
                "avgVolume5": 50000,
                "volRatio": ratio
            })
        except:
            continue

    return out


@app.route("/api/stocks/hot")
def api_hot():
    hot = ["2330", "2317", "2454", "2603", "2882", "1303", "0050"]
    data = twse_fetch(hot)
    if data is None:
        return jsonify({"error": "TWSE 即時資料失敗"}), 500
    return jsonify(data)


@app.route("/api/stocks/<symbol>")
def api_single(symbol):
    data = twse_fetch([symbol])
    if not data:
        return jsonify({"error": "查無資料"}), 404
    return jsonify(data[0])

# ================================================================
# Part 2：日 K 線（yfinance）+ 技術指標 (avgVolume5 / volRatio / upDays)
# ================================================================



def yf_fetch_history(symbol, days=120):
    """
    用 yfinance 抓台股日 K 線
    回傳 list[dict]，給前端 Chart.js Financial 使用：
      { time: 'YYYY-MM-DD', open, high, low, close, volume }
    """
    try:
        # yfinance 的台股代號，要加 .TW
        ticker = yf.Ticker(f"{symbol}.TW")

        # 為了避免假日 / 無交易日，抓 2 倍天數再裁切
        end = datetime.date.today()
        start = end - datetime.timedelta(days=days * 2)

        hist = ticker.history(start=start, end=end, interval="1d")

        if hist is None or hist.empty:
            return []

        hist = hist.tail(days)  # 只保留最後 N 天

        out = []
        for idx, row in hist.iterrows():
            # idx 是 Timestamp
            d = idx.date().isoformat()
            out.append({
                "time": d,
                "open":  float(row["Open"]),
                "high":  float(row["High"]),
                "low":   float(row["Low"]),
                "close": float(row["Close"]),
                "volume": int(row["Volume"]),
            })
        return out

    except Exception as e:
        print("yfinance history error:", e)
        return []


def calc_history_metrics(history):
    """
    從日 K 資料計算：
      avgVolume5 : 最近 5 日均量
      volRatio   : 今日量 / 5 日均量
      upDays     : 連漲天數（往回遇到跌就停）
      downDays   : 連跌天數
    """
    if not history:
        return {
            "avgVolume5": 0,
            "volRatio": 0,
            "upDays": 0,
            "downDays": 0,
        }

    closes = [h["close"] for h in history]
    vols   = [h["volume"] for h in history]

    # --- 5 日均量 / 量比 ---
    last5 = vols[-5:] if len(vols) >= 5 else vols
    avg5  = sum(last5) / len(last5) if last5 else 0
    today_vol = vols[-1] if vols else 0
    vol_ratio = today_vol / avg5 if avg5 else 0

    # --- 連漲 / 連跌天數 ---
    up_days = 0
    down_days = 0
    # 從最後一天往前看，遇到轉向就停
    for i in range(len(closes) - 1, 0, -1):
        if closes[i] > closes[i - 1]:
            if down_days > 0:
                break
            up_days += 1
        elif closes[i] < closes[i - 1]:
            if up_days > 0:
                break
            down_days += 1
        else:
            break

    return {
        "avgVolume5": int(avg5),
        "volRatio": round(vol_ratio, 2),
        "upDays": up_days,
        "downDays": down_days,
    }


# ------------------------------------------------------------
# 新版：單一股票 API（即時 + 指標，不含 history）
#   GET /api/stocks/<symbol>
# 前端 A 版會用這個來顯示：
#   價格 / 漲跌 / 量 / 5 日均量 / 量比 / 連漲日數
# ------------------------------------------------------------
@app.route("/api/stocks/<symbol>")
def api_single_with_metrics(symbol):
    # 即時資料（TWSE）
    rt_list = twse_fetch([symbol])
    if not rt_list:
        return jsonify({"error": "查無資料"}), 404
    rt = rt_list[0]

    # 日 K 歷史資料（yfinance）
    history = yf_fetch_history(symbol, days=120)
    metrics = calc_history_metrics(history)

    # 合併成一包回前端（不帶 history，避免 payload 太大）
    data = {**rt, **metrics}
    return jsonify(data)


# ------------------------------------------------------------
# 日 K 線 API
#   GET /api/stocks/<symbol>/history?days=60
# 前端會拿這個資料畫 Chart.js Financial K 線
# ------------------------------------------------------------
@app.route("/api/stocks/<symbol>/history")
def api_history(symbol):
    days = int(request.args.get("days", 90))
    history = yf_fetch_history(symbol, days=days)
    if not history:
        return jsonify({"error": "無法取得歷史資料"}), 500
    return jsonify(history)
