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
        "id": "kr_semi", "market": "KR", "emoji": "💾", "name": "국내 반도체",
        "desc": "SK하이닉스·삼성전자·SK스퀘어 대형 메모리 축", "etfs": ["091160.KS"],
        "stocks": [
            {"symbol": "000660.KS", "name": "SK하이닉스"}, {"symbol": "005930.KS", "name": "삼성전자"}, {"symbol": "402340.KS", "name": "SK스퀘어"},
        ],
    },
    {
        "id": "kr_sobujang", "market": "KR", "emoji": "🔧", "name": "국내 반도체 소부장",
        "desc": "전공정·HBM 본더·기판·패키징 핵심 소부장", "etfs": [],
        "stocks": [
            {"symbol": "036930.KQ", "name": "주성엔지니어링"}, {"symbol": "240810.KQ", "name": "원익IPS"},
            {"symbol": "080220.KQ", "name": "제주반도체"}, {"symbol": "042700.KS", "name": "한미반도체"},
            {"symbol": "007660.KS", "name": "이수페타시스"}, {"symbol": "353200.KS", "name": "대덕전자"},
            {"symbol": "222800.KQ", "name": "심텍"}, {"symbol": "095610.KQ", "name": "테스"},
            {"symbol": "323280.KQ", "name": "태성"}, {"symbol": "356860.KQ", "name": "티엘비"},
        ],
    },
    {
        "id": "kr_power", "market": "KR", "emoji": "⚡", "name": "국내 변압 & 전선",
        "desc": "북미 전력망 증설·초고압 변압기·전선 수혜", "etfs": [],
        "stocks": [
            {"symbol": "267260.KS", "name": "HD현대일렉트릭"}, {"symbol": "298040.KS", "name": "효성중공업"},
            {"symbol": "010120.KS", "name": "LS ELECTRIC"}, {"symbol": "062040.KS", "name": "산일전기"},
            {"symbol": "000500.KS", "name": "가온전선"}, {"symbol": "006340.KS", "name": "대원전선"}, {"symbol": "024840.KQ", "name": "KBI메탈"},
        ],
    },
    {
        "id": "kr_mlcc", "market": "KR", "emoji": "🔋", "name": "국내 MLCC",
        "desc": "AI 서버·전장용 적층세라믹콘덴서·기판", "etfs": [],
        "stocks": [
            {"symbol": "009150.KS", "name": "삼성전기"}, {"symbol": "001820.KS", "name": "삼화콘덴서"}, {"symbol": "011070.KS", "name": "LG이노텍"},
        ],
    },
    {
        "id": "kr_robot", "market": "KR", "emoji": "🤖", "name": "국내 로봇",
        "desc": "휴머노이드·감속기·액추에이터·물류로봇 전 종목", "etfs": [],
        "stocks": [
            {"symbol": "319400.KQ", "name": "현대무벡스"}, {"symbol": "108490.KQ", "name": "로보티즈"},
            {"symbol": "058610.KQ", "name": "에스피지"}, {"symbol": "090360.KQ", "name": "로보스타"},
            {"symbol": "466100.KQ", "name": "클로봇"}, {"symbol": "125490.KQ", "name": "한라캐스트"},
            {"symbol": "448900.KQ", "name": "한국피아이엠"}, {"symbol": "437730.KQ", "name": "삼현"},
            {"symbol": "030530.KQ", "name": "원익홀딩스"}, {"symbol": "101170.KQ", "name": "우림피티에스"},
            {"symbol": "277810.KQ", "name": "레인보우로보틱스"}, {"symbol": "484810.KQ", "name": "티엑스알로보틱스"},
            {"symbol": "270660.KQ", "name": "에브리봇"}, {"symbol": "264850.KQ", "name": "이랜시스"},
        ],
    },
    {
        "id": "kr_battery", "market": "KR", "emoji": "🔌", "name": "국내 이차전지&ESS",
        "desc": "ESS 전력저장장치·배터리 셀·양극재", "etfs": [],
        "stocks": [
            {"symbol": "373220.KS", "name": "LG에너지솔루션"}, {"symbol": "006400.KS", "name": "삼성SDI"},
            {"symbol": "003670.KS", "name": "포스코퓨처엠"}, {"symbol": "086520.KQ", "name": "에코프로"},
        ],
    },
    {
        "id": "kr_cyber", "market": "KR", "emoji": "🛡️", "name": "국내 보안 · 양자암호",
        "desc": "지수 헷지 성격의 보안·양자내성암호(PQC)", "etfs": [],
        "stocks": [
            {"symbol": "053800.KQ", "name": "안랩"}, {"symbol": "356680.KQ", "name": "엑스게이트"},
            {"symbol": "263860.KQ", "name": "지니언스"}, {"symbol": "042510.KQ", "name": "라온시큐어"},
        ],
    },
    {
        "id": "kr_defense", "market": "KR", "emoji": "🚀", "name": "국내 방산 · 원전 · 바이오",
        "desc": "두산에너빌리티·방산·바이오 주요주", "etfs": [],
        "stocks": [
            {"symbol": "034020.KS", "name": "두산에너빌리티"}, {"symbol": "012450.KS", "name": "한화에어로스페이스"},
            {"symbol": "207940.KS", "name": "삼성바이오로직스"}, {"symbol": "196170.KQ", "name": "알테오젠"},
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
