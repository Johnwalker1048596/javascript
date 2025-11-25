from flask import Flask, jsonify, request
from flask_cors import CORS
import yfinance as yf
import datetime

app = Flask(__name__)
CORS(app)

# 強勢股固定列表
HOT_LIST = ["2330", "2317", "2454", "2603", "2882", "1303", "0050"]


# ----------------------------
# 強勢股：抓現在價格（yfinance）
# ----------------------------
@app.route("/api/stocks/hot")
def api_hot():
    out = []
    for symbol in HOT_LIST:
        ticker = yf.Ticker(f"{symbol}.TW")
        info = ticker.history(period="2d")  # 抓近兩根 K，方便算漲跌

        if info.empty:
            continue

        price = float(info["Close"].iloc[-1])
        prev = float(info["Close"].iloc[-2])
        change = price - prev
        pct = (change / prev * 100) if prev != 0 else 0

        out.append({
            "symbol": symbol,
            "price": price,
            "change": round(change, 2),
            "changePercent": round(pct, 2),
            "volume": int(ticker.history(period="1d")["Volume"].iloc[-1])
        })

    return jsonify(out)


# ----------------------------
# 查詢單一股票當日價格
# ----------------------------
@app.route("/api/stocks/<symbol>")
def api_single(symbol):
    ticker = yf.Ticker(f"{symbol}.TW")
    data = ticker.history(period="2d")

    if data.empty:
        return jsonify({"error": "查無此股"}), 404

    price = float(data["Close"].iloc[-1])
    prev = float(data["Close"].iloc[-2])
    change = price - prev

    return jsonify({
        "symbol": symbol,
        "price": price,
        "change": round(change, 2)
    })


# ----------------------------
# 抓日 K 線：折線圖版（最穩定）
# ----------------------------
@app.route("/api/stocks/<symbol>/history")
def api_history(symbol):
    days = int(request.args.get("days", 120))

    ticker = yf.Ticker(f"{symbol}.TW")
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days * 2)

    hist = ticker.history(start=start, end=end, interval="1d")

    if hist.empty:
        return jsonify([])

    hist = hist.tail(days)

    out = []
    for idx, row in hist.iterrows():
        out.append({
            "date": idx.strftime("%Y-%m-%d"),
            "close": float(row["Close"]),
            "volume": int(row["Volume"])
        })

    return jsonify(out)


if __name__ == "__main__":
    print("🔥 後端啟動：http://127.0.0.1:5000")
    app.run(host="0.0.0.0", port=5000, debug=True)
