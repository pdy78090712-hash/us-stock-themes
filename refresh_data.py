#!/usr/bin/env python3
"""미국 주식 테마별 시세판용 data.json 생성 스크립트.

Yahoo Finance 차트 API에서 지수·ETF·종목 시세를 받아 이 폴더의 data.json을 갱신한다.
사용법:  python3 refresh_data.py
"""
import concurrent.futures
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
KST = timezone(timedelta(hours=9))

INDICES = [
    {"symbol": "^GSPC", "name": "S&P 500"},
    {"symbol": "^IXIC", "name": "나스닥"},
    {"symbol": "^SOX", "name": "필라델피아 반도체"},
    {"symbol": "KRW=X", "name": "원/달러"},
]

THEMES = [
    {
        "id": "semi",
        "emoji": "💾",
        "name": "AI 반도체 · HBM",
        "desc": "수출통제 변수 속 대형주·메모리·장비 차별화",
        "etfs": ["SOXX", "SMH"],
        "stocks": [
            {"symbol": "NVDA", "name": "엔비디아"},
            {"symbol": "MU", "name": "마이크론"},
            {"symbol": "AVGO", "name": "브로드컴"},
            {"symbol": "AMD", "name": "AMD"},
            {"symbol": "TSM", "name": "TSMC"},
        ],
    },
    {
        "id": "aisw",
        "emoji": "🧠",
        "name": "AI SW · 클라우드",
        "desc": "인프라에서 실제 AI 수익화·어댑터로 이동",
        "etfs": ["IGV", "ARTY"],
        "stocks": [
            {"symbol": "MSFT", "name": "마이크로소프트"},
            {"symbol": "GOOGL", "name": "알파벳"},
            {"symbol": "PLTR", "name": "팔란티어"},
            {"symbol": "ORCL", "name": "오라클"},
        ],
    },
    {
        "id": "cyber",
        "emoji": "🛡️",
        "name": "사이버보안 · 양자암호",
        "desc": "NSA 차세대 암호 권고 · 자금 유입 1순위 테마",
        "etfs": ["CIBR", "BUG"],
        "stocks": [
            {"symbol": "PANW", "name": "팔로알토 네트웍스"},
            {"symbol": "CRWD", "name": "크라우드스트라이크"},
            {"symbol": "FTNT", "name": "포티넷"},
        ],
    },
    {
        "id": "power",
        "emoji": "⚡",
        "name": "전력 인프라 · 원전(SMR)",
        "desc": "데이터센터 전력 병목 해소 · 인허가 완화 수혜",
        "etfs": ["GRID", "NLR"],
        "stocks": [
            {"symbol": "VST", "name": "비스트라"},
            {"symbol": "CEG", "name": "컨스텔레이션 에너지"},
            {"symbol": "OKLO", "name": "오클로"},
            {"symbol": "VRT", "name": "버티브"},
        ],
    },
    {
        "id": "robot",
        "emoji": "🤖",
        "name": "피지컬 AI · 로보틱스",
        "desc": "자율주행·휴머노이드·물리 세계 확장",
        "etfs": ["BOTZ", "TCAI"],
        "stocks": [
            {"symbol": "TSLA", "name": "테슬라"},
            {"symbol": "ISRG", "name": "인튜이티브 서지컬"},
            {"symbol": "SYM", "name": "심보틱"},
        ],
    },
    {
        "id": "qubio",
        "emoji": "⚛️",
        "name": "양자컴퓨팅 · 바이오",
        "desc": "고변동성 양자 테마 vs 비만치료제·AI 신약",
        "etfs": ["QTUM", "XBI"],
        "stocks": [
            {"symbol": "IONQ", "name": "아이온큐"},
            {"symbol": "RGTI", "name": "리제티 컴퓨팅"},
            {"symbol": "LLY", "name": "일라이 릴리"},
            {"symbol": "TEM", "name": "템퍼스 AI"},
        ],
    },
]


def fetch_yahoo(symbol):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{urllib.parse.quote(symbol)}?interval=1d&range=5d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    res = payload["chart"]["result"][0]
    meta = res["meta"]
    closes = [
        c
        for c in res.get("indicators", {}).get("quote", [{}])[0].get("close", [])
        if c is not None
    ]
    price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    prev_1d = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    prev_5d = meta.get("chartPreviousClose") or (closes[0] if closes else price)
    high_52w = meta.get("fiftyTwoWeekHigh")

    chg_1d = ((price - prev_1d) / prev_1d * 100) if (price and prev_1d) else 0.0
    chg_5d = ((price - prev_5d) / prev_5d * 100) if (price and prev_5d) else 0.0
    dd_52w = ((price - high_52w) / high_52w * 100) if (price and high_52w) else None

    return {
        "symbol": symbol,
        "price": round(float(price), 2) if price is not None else None,
        "chg_1d": round(float(chg_1d), 2),
        "chg_5d": round(float(chg_5d), 2),
        "high_52w": round(float(high_52w), 2) if high_52w else None,
        "dd_52w": round(float(dd_52w), 1) if dd_52w is not None else None,
    }


def build_payload():
    all_symbols = [x["symbol"] for x in INDICES]
    for t in THEMES:
        for s in t["stocks"]:
            all_symbols.append(s["symbol"])
        for e in t["etfs"]:
            all_symbols.append(e)
    all_symbols = list(dict.fromkeys(all_symbols))

    quotes = {}
    empty = lambda sym: {"symbol": sym, "price": None, "chg_1d": 0.0, "chg_5d": 0.0, "dd_52w": None}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        future_map = {ex.submit(fetch_yahoo, sym): sym for sym in all_symbols}
        for fut in concurrent.futures.as_completed(future_map):
            sym = future_map[fut]
            try:
                quotes[sym] = fut.result()
            except Exception:
                quotes[sym] = empty(sym)

    idx_out = [{**i, **quotes.get(i["symbol"], {})} for i in INDICES]

    themes_out = []
    for t in THEMES:
        stocks_out = [
            {**s, **quotes.get(s["symbol"], {}), "pinned": False} for s in t["stocks"]
        ]
        etfs_out = [{"symbol": e, **quotes.get(e, {})} for e in t["etfs"]]
        themes_out.append(
            {
                "id": t["id"],
                "emoji": t["emoji"],
                "name": t["name"],
                "desc": t["desc"],
                "etfs": etfs_out,
                "stocks": stocks_out,
            }
        )

    updated = datetime.now(KST).strftime("%m/%d %H:%M")
    return {"indices": idx_out, "themes": themes_out, "pins": [], "updated": updated}


def main():
    payload = build_payload()
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    missing = [
        s["symbol"]
        for t in payload["themes"]
        for s in t["stocks"]
        if s.get("price") is None
    ]
    print(f"wrote {OUT_PATH} updated={payload['updated']} themes={len(payload['themes'])} missing={missing}")


if __name__ == "__main__":
    main()
