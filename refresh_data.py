#!/usr/bin/env python3
"""한·미 주식 테마별 시세판 및 주요 뉴스 data.json 생성 스크립트."""
import concurrent.futures
import json
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
KST = timezone(timedelta(hours=9))

INDICES = [
    {"symbol": "^GSPC", "name": "S&P 500", "market": "US"},
    {"symbol": "^IXIC", "name": "나스닥", "market": "US"},
    {"symbol": "^SOX", "name": "필라델피아 반도체", "market": "US"},
    {"symbol": "KRW=X", "name": "원/달러", "market": "US"},
    {"symbol": "ES=F", "name": "🇺🇸 S&P500 미니선물", "market": "US"},
    {"symbol": "NQ=F", "name": "🇺🇸 나스닥100 미니선물", "market": "US"},
    {"symbol": "YM=F", "name": "🇺🇸 다우 미니선물", "market": "US"},
    {"symbol": "^KS11", "name": "코스피", "market": "KR"},
    {"symbol": "^KQ11", "name": "코스닥", "market": "KR"},
    {"symbol": "KOSPI_NIGHT", "name": "🌙 코스피200 야간선물", "market": "KR"},
    {"symbol": "KOSPI_DAY", "name": "☀️ 코스피200 주간선물", "market": "KR"},
]

THEMES = [
    {
        "id": "semi", "market": "US", "emoji": "💾", "name": "AI 반도체 · HBM",
        "desc": "수출통제 변수 속 대형주·메모리·장비 차별화", "etfs": ["SOXX", "SMH"],
        "stocks": [
            {"symbol": "NVDA", "name": "엔비디아"}, {"symbol": "MU", "name": "마이크론"},
            {"symbol": "AVGO", "name": "브로드컴"}, {"symbol": "AMD", "name": "AMD"}, {"symbol": "TSM", "name": "TSMC"},
        ],
    },
    {
        "id": "aisw", "market": "US", "emoji": "🧠", "name": "AI SW · 클라우드",
        "desc": "인프라에서 실제 AI 수익화·어댑터로 이동", "etfs": ["IGV", "ARTY"],
        "stocks": [
            {"symbol": "MSFT", "name": "마이크로소프트"}, {"symbol": "GOOGL", "name": "알파벳"},
            {"symbol": "PLTR", "name": "팔란티어"}, {"symbol": "ORCL", "name": "오라클"},
        ],
    },
    {
        "id": "cyber", "market": "US", "emoji": "🛡️", "name": "사이버보안 · 양자암호",
        "desc": "NSA 차세대 암호 권고 · 자금 유입 1순위 테마", "etfs": ["CIBR", "BUG"],
        "stocks": [
            {"symbol": "PANW", "name": "팔로알토 네트웍스"}, {"symbol": "CRWD", "name": "크라우드스트라이크"}, {"symbol": "FTNT", "name": "포티넷"},
        ],
    },
    {
        "id": "power", "market": "US", "emoji": "⚡", "name": "전력 인프라 · 원전(SMR)",
        "desc": "데이터센터 전력 병목 해소 · 인허가 완화 수혜", "etfs": ["GRID", "NLR"],
        "stocks": [
            {"symbol": "VST", "name": "비스트라"}, {"symbol": "CEG", "name": "컨스텔레이션 에너지"},
            {"symbol": "OKLO", "name": "오클로"}, {"symbol": "VRT", "name": "버티브"},
        ],
    },
    {
        "id": "robot", "market": "US", "emoji": "🤖", "name": "피지컬 AI · 로보틱스",
        "desc": "자율주행·휴머노이드·물리 세계 확장", "etfs": ["BOTZ", "TCAI"],
        "stocks": [
            {"symbol": "TSLA", "name": "테슬라"}, {"symbol": "ISRG", "name": "인튜이티브 서지컬"}, {"symbol": "SYM", "name": "심보틱"},
        ],
    },
    {
        "id": "qubio", "market": "US", "emoji": "⚛️", "name": "양자컴퓨팅 · 바이오",
        "desc": "고변동성 양자 테마 vs 비만치료제·AI 신약", "etfs": ["QTUM", "XBI"],
        "stocks": [
            {"symbol": "IONQ", "name": "아이온큐"}, {"symbol": "RGTI", "name": "리제티 컴퓨팅"},
            {"symbol": "LLY", "name": "일라이 릴리"}, {"symbol": "TEM", "name": "템퍼스 AI"},
        ],
    },
    {
        "id": "kr_semi", "market": "KR", "emoji": "💾", "name": "국내 반도체 · HBM · 기판",
        "desc": "SK하이닉스·삼성전자 중심 AI 메모리·소부장·MLCC", "etfs": ["091160.KS"],
        "stocks": [
            {"symbol": "000660.KS", "name": "SK하이닉스"}, {"symbol": "005930.KS", "name": "삼성전자"},
            {"symbol": "009150.KS", "name": "삼성전기"}, {"symbol": "042700.KS", "name": "한미반도체"},
        ],
    },
    {
        "id": "kr_power", "market": "KR", "emoji": "⚡", "name": "국내 전력기기 · 원전",
        "desc": "북미 변압기 증설·SMR 원전 주기기 수혜", "etfs": [],
        "stocks": [
            {"symbol": "267260.KS", "name": "HD현대일렉트릭"}, {"symbol": "034020.KS", "name": "두산에너빌리티"},
            {"symbol": "298040.KS", "name": "효성중공업"}, {"symbol": "010120.KS", "name": "LS ELECTRIC"},
        ],
    },
    {
        "id": "kr_cyber", "market": "KR", "emoji": "🛡️", "name": "국내 보안 · 양자암호",
        "desc": "금융권 해킹 대응·양자내성암호(PQC) 전환 수혜", "etfs": [],
        "stocks": [
            {"symbol": "053800.KQ", "name": "안랩"}, {"symbol": "356680.KQ", "name": "엑스게이트"},
            {"symbol": "263860.KQ", "name": "지니언스"}, {"symbol": "042510.KQ", "name": "라온시큐어"},
        ],
    },
    {
        "id": "kr_robot", "market": "KR", "emoji": "🤖", "name": "국내 로보틱스 · 자율주행",
        "desc": "휴머노이드·협동로봇·모빌리티 피지컬 AI", "etfs": [],
        "stocks": [
            {"symbol": "277810.KQ", "name": "레인보우로보틱스"}, {"symbol": "454910.KS", "name": "두산로보틱스"}, {"symbol": "005380.KS", "name": "현대차"},
        ],
    },
    {
        "id": "kr_defense", "market": "KR", "emoji": "🚀", "name": "국내 방산 · 우주항공",
        "desc": "글로벌 수주 잔고·지정학 리스크 방어주", "etfs": [],
        "stocks": [
            {"symbol": "012450.KS", "name": "한화에어로스페이스"}, {"symbol": "079550.KS", "name": "LIG넥스원"}, {"symbol": "047810.KS", "name": "한국항공우주"},
        ],
    },
    {
        "id": "kr_bio", "market": "KR", "emoji": "💊", "name": "국내 바이오 · 헬스케어",
        "desc": "CDMO 수주·기술수출·JP모건 헬스케어 모멘텀", "etfs": [],
        "stocks": [
            {"symbol": "207940.KS", "name": "삼성바이오로직스"}, {"symbol": "068270.KS", "name": "셀트리온"}, {"symbol": "196170.KQ", "name": "알테오젠"},
        ],
    },
]


def fetch_yahoo(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=5d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    res = payload["chart"]["result"][0]
    meta = res["meta"]
    closes = [c for c in res.get("indicators", {}).get("quote", [{}])[0].get("close", []) if c is not None]
    price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    prev_1d = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    prev_5d = meta.get("chartPreviousClose") or (closes[0] if closes else price)
    high_52w = meta.get("fiftyTwoWeekHigh")
    return {
        "symbol": symbol,
        "price": round(float(price), 2) if price is not None else None,
        "chg_1d": round(float(((price - prev_1d) / prev_1d * 100) if (price and prev_1d) else 0.0), 2),
        "chg_5d": round(float(((price - prev_5d) / prev_5d * 100) if (price and prev_5d) else 0.0), 2),
        "high_52w": round(float(high_52w), 2) if high_52w else None,
        "dd_52w": round(float(((price - high_52w) / high_52w * 100)), 1) if (price and high_52w) else None,
    }


def fetch_news():
    feeds = [
        ("KR", "https://news.google.com/rss/search?q=%EC%BD%94%EC%8A%A4%ED%94%BC+OR+SK%ED%95%98%EC%9D%B4%EB%8B%89%EC%8A%A4+OR+%EB%B0%98%EB%8F%84%EC%B2%B4&hl=ko&gl=KR&ceid=KR:ko"),
        ("US", "https://news.google.com/rss/search?q=US+stock+market+OR+semiconductor+OR+Fed&hl=en-US&gl=US&ceid=US:en"),
    ]
    out = []
    for market, url in feeds:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as r:
                root = ET.fromstring(r.read())
            for it in root.findall(".//item")[:8]:
                raw_title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                pub = (it.findtext("pubDate") or "").strip()
                title, source = raw_title.rsplit(" - ", 1) if " - " in raw_title else (raw_title, "")
                ts, time_str = 0.0, ""
                if pub:
                    try:
                        dt = parsedate_to_datetime(pub).astimezone(KST)
                        ts, time_str = dt.timestamp(), dt.strftime("%m/%d %H:%M")
                    except Exception:
                        pass
                out.append({"market": market, "title": title.strip(), "source": source.strip(), "link": link, "time": time_str, "ts": ts})
        except Exception:
            pass
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out[:16]


def fetch_krx_futures():
    import re
    out = {}
    try:
        req = urllib.request.Request("https://krxviz.com/futures", headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")
        for key, px_id, chg_id in [("KOSPI_NIGHT", "n-px", "n-chg"), ("KOSPI_DAY", "d-px", "d-chg")]:
            m_px = re.search(rf'id="{px_id}"[^>]*>([\d.,]+)<', html)
            m_chg = re.search(rf'id="{chg_id}"[^>]*>([^<]+)<', html)
            if m_px:
                price = float(m_px.group(1).replace(",", ""))
                pct = 0.0
                if m_chg:
                    m_pct = re.search(r'\(([+-]?[\d.]+)%\)', m_chg.group(1))
                    if m_pct:
                        pct = float(m_pct.group(1))
                out[key] = {"symbol": key, "price": price, "chg_1d": pct, "chg_5d": pct, "dd_52w": None}
    except Exception:
        pass
    return out


def fetch_charts():
    charts = {}
    for key, sym, rng, itv in [
        ("NQ=F", "NQ=F", "5d", "1h"),
        ("ES=F", "ES=F", "5d", "1h"),
        ("^KS11", "^KS11", "1mo", "1d"),
    ]:
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval={itv}&range={rng}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as r:
                res = json.loads(r.read().decode("utf-8"))["chart"]["result"][0]
            ts_list = res.get("timestamp", [])
            q = res.get("indicators", {}).get("quote", [{}])[0]
            opens, highs, lows, closes = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", [])
            pts = []
            for t, o, h, l, c in zip(ts_list, opens, highs, lows, closes):
                if None not in (o, h, l, c):
                    from datetime import datetime
                    dt = datetime.fromtimestamp(t, tz=KST)
                    lbl = dt.strftime("%m/%d %H:%M") if itv == "1h" else dt.strftime("%m/%d")
                    pts.append({"t": lbl, "o": round(float(o), 2), "h": round(float(h), 2), "l": round(float(l), 2), "c": round(float(c), 2)})
            charts[key] = pts[-36:]
        except Exception:
            charts[key] = []
    try:
        req = urllib.request.Request("https://krxviz.com/api/futures/k200/hist", headers={"User-Agent": "Mozilla/5.0"})
        d = json.loads(urllib.request.urlopen(req, timeout=6).read().decode("utf-8"))
        days = d.get("days", [])[-36:]
        pts = []
        for row in days:
            dt_s = str(row.get("d") or "")
            o, h, l, c = row.get("o"), row.get("h"), row.get("l"), row.get("c")
            if None not in (o, h, l, c):
                lbl = f"{dt_s[4:6]}/{dt_s[6:8]}" if len(dt_s) == 8 else dt_s
                pts.append({"t": lbl, "o": round(float(o), 2), "h": round(float(h), 2), "l": round(float(l), 2), "c": round(float(c), 2)})
        charts["KOSPI_FUT"] = pts
    except Exception:
        charts["KOSPI_FUT"] = []
    return charts


def main():
    all_symbols = [x["symbol"] for x in INDICES if not x["symbol"].startswith("KOSPI_")]
    for t in THEMES:
        all_symbols.extend(s["symbol"] for s in t["stocks"])
        all_symbols.extend(t["etfs"])
    all_symbols = list(dict.fromkeys(all_symbols))

    quotes = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(fetch_yahoo, sym): sym for sym in all_symbols}
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            try:
                quotes[sym] = fut.result()
            except Exception:
                quotes[sym] = {"symbol": sym, "price": None, "chg_1d": 0.0, "chg_5d": 0.0, "dd_52w": None}
    quotes.update(fetch_krx_futures())

    payload = {
        "indices": [{**i, **quotes.get(i["symbol"], {})} for i in INDICES],
        "themes": [
            {
                "id": t["id"], "market": t["market"], "emoji": t["emoji"], "name": t["name"], "desc": t["desc"],
                "etfs": [{"symbol": e, **quotes.get(e, {})} for e in t["etfs"]],
                "stocks": [{**s, **quotes.get(s["symbol"], {}), "market": t["market"]} for s in t["stocks"]],
            }
            for t in THEMES
        ],
        "news": fetch_news(),
        "charts": fetch_charts(),
        "updated": time.strftime("%m/%d %H:%M", time.localtime()),
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("Updated", OUT_PATH, "at", payload["updated"])


if __name__ == "__main__":
    main()
