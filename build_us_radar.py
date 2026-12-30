#!/usr/bin/env python3
"""🇺🇸 미증시 레이더(us-radar.json) 생성 스크립트.

Yahoo Finance 차트 API(range=1y, interval=1d)로 미국장 마감 시세·등락률·거래대금(달러)·
52주 최고가 대비 이격률을 병렬 수집해 지수 5종, 빅테크 9종목, 미국 테마 12개,
상승 상위 15, 52주 신고가·근접 리스트를 만든다.
"""
import concurrent.futures
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(BASE, "us-radar.json")
KST = timezone(timedelta(hours=9))
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    ET = timezone(timedelta(hours=-5))

INDICES = [
    ("S&P500", "^GSPC"),
    ("나스닥", "^IXIC"),
    ("다우", "^DJI"),
    ("필라델피아 반도체", "^SOX"),
    ("원/달러", "KRW=X"),
]

BIGTECH = ["AAPL", "GOOGL", "META", "NVDA", "MU", "TSLA", "AMZN", "MSFT", "CRWV"]

STOCK_NAMES = {
    # 01 보안
    "S": "센티넬원", "OKTA": "옥타", "FTNT": "포티넷", "PANW": "팔로알토 네트웍스",
    "CRWD": "크라우드스트라이크", "ZS": "지스케일러", "NET": "클라우드플레어",
    # 02 양자
    "IONQ": "아이온큐", "ARQQ": "아르킷퀀텀", "RGTI": "리게티컴퓨팅",
    "QBTS": "디웨이브퀀텀", "QUBT": "퀀텀컴퓨팅", "LAES": "실SQ",
    # 03 비만·바이오
    "MRNA": "모더나", "REGN": "리제네론", "AMGN": "암젠", "LLY": "일라이릴리",
    "NVO": "노보노디스크", "VKTX": "바이킹테라퓨틱스", "VRTX": "버텍스",
    # 04 에너지·석유
    "COP": "코노코필립스", "CVX": "셰브론", "XOM": "엑슨모빌", "SLB": "슐럼버거", "OXY": "옥시덴탈",
    # 05 미디어·게임
    "SPOT": "스포티파이", "RBLX": "로블록스", "DIS": "디즈니", "U": "유니티", "NFLX": "넷플릭스",
    # 06 소비·리테일
    "MCD": "맥도날드", "COST": "코스트코", "WMT": "월마트", "SBUX": "스타벅스",
    "HD": "홈디포", "TGT": "타깃",
    # 07 AI 소프트웨어
    "PLTR": "팔란티어", "NOW": "서비스나우", "SNOW": "스노우플레이크", "CRM": "세일즈포스",
    "DDOG": "데이터독", "ADBE": "어도비",
    # 08 전기차·자율주행
    "XPEV": "샤오펑", "RIVN": "리비안", "LI": "리오토", "NIO": "니오", "TSLA": "테슬라", "LCID": "루시드",
    # 09 AI 반도체·HBM
    "NVDA": "엔비디아", "MU": "마이크론", "AMD": "AMD", "AVGO": "브로드컴", "TSM": "TSMC",
    "ASML": "ASML", "QCOM": "퀄컴", "INTC": "인텔", "ARM": "ARM",
    # 10 빅테크·클라우드
    "AAPL": "애플", "GOOGL": "구글", "META": "메타", "MSFT": "MS", "AMZN": "아마존",
    "ORCL": "오라클", "CRWV": "코어위브",
    # 11 원전·전력인프라
    "VRT": "버티브", "CEG": "컨스텔레이션", "VST": "비스트라", "SMR": "뉴스케일",
    "OKLO": "오클로", "ETN": "이튼", "GEV": "GE버노바",
    # 12 우주·방산
    "RKLB": "로켓랩", "ASTS": "AST스페이스모바일", "LMT": "록히드마틴",
    "JOBY": "조비에비에이션", "KTOS": "크라토스",
}

THEMES = [
    {"no": "01", "name": "보안", "kr": ["보안"],
     "stocks": ["S", "OKTA", "FTNT", "PANW", "CRWD", "ZS", "NET"]},
    {"no": "02", "name": "양자", "kr": ["양자암호"],
     "stocks": ["IONQ", "ARQQ", "RGTI", "QBTS", "QUBT", "LAES"]},
    {"no": "03", "name": "비만·바이오", "kr": ["비만치료제", "제약·바이오"],
     "stocks": ["MRNA", "REGN", "AMGN", "LLY", "NVO", "VKTX", "VRTX"]},
    {"no": "04", "name": "에너지·석유", "kr": ["석유·에너지"],
     "stocks": ["COP", "CVX", "XOM", "SLB", "OXY"]},
    {"no": "05", "name": "미디어·게임", "kr": ["게임", "콘텐츠·미디어"],
     "stocks": ["SPOT", "RBLX", "DIS", "U", "NFLX"]},
    {"no": "06", "name": "소비·리테일", "kr": ["유통·소비"],
     "stocks": ["MCD", "COST", "WMT", "SBUX", "HD", "TGT"]},
    {"no": "07", "name": "AI 소프트웨어", "kr": ["AI 소프트웨어"],
     "stocks": ["PLTR", "NOW", "SNOW", "CRM", "DDOG", "ADBE"]},
    {"no": "08", "name": "전기차·자율주행", "kr": ["2차전지·전기차", "자율주행"],
     "stocks": ["XPEV", "RIVN", "LI", "NIO", "TSLA", "LCID"]},
    {"no": "09", "name": "AI 반도체·HBM", "kr": ["반도체", "HBM"],
     "stocks": ["NVDA", "MU", "AMD", "AVGO", "TSM", "ASML", "QCOM", "INTC", "ARM"]},
    {"no": "10", "name": "빅테크·클라우드", "kr": ["AI·클라우드"],
     "stocks": ["AAPL", "GOOGL", "META", "MSFT", "AMZN", "ORCL", "CRWV"]},
    {"no": "11", "name": "원전·전력인프라", "kr": ["전력설비", "원전"],
     "stocks": ["VRT", "CEG", "VST", "SMR", "OKLO", "ETN", "GEV"]},
    {"no": "12", "name": "우주·방산", "kr": ["우주항공", "방산"],
     "stocks": ["RKLB", "ASTS", "LMT", "JOBY", "KTOS"]},
]

WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


def fetch_chart(symbol):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{urllib.parse.quote(symbol)}?range=1y&interval=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    last_err = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            res = payload["chart"]["result"][0]
            meta = res.get("meta") or {}
            ts = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            closes = q.get("close") or []
            volumes = q.get("volume") or []
            highs = q.get("high") or []
            valid = []
            for i, c in enumerate(closes):
                if c is None:
                    continue
                valid.append((
                    ts[i] if i < len(ts) else None,
                    float(c),
                    float(volumes[i]) if i < len(volumes) and volumes[i] is not None else 0.0,
                    float(highs[i]) if i < len(highs) and highs[i] is not None else None,
                ))
            if not valid:
                raise ValueError("no bars")
            last_ts, last_close, last_vol, _ = valid[-1]
            price = meta.get("regularMarketPrice")
            price = float(price) if price is not None else last_close
            prev = valid[-2][1] if len(valid) >= 2 else meta.get("chartPreviousClose")
            chg_1d = ((price - prev) / prev * 100.0) if (price and prev) else 0.0
            high52 = meta.get("fiftyTwoWeekHigh")
            if not high52:
                hs = [h for _, _, _, h in valid if h is not None]
                high52 = max(hs) if hs else None
            high52 = float(high52) if high52 else None
            dd52 = ((price - high52) / high52 * 100.0) if (price and high52) else None
            gmtoffset = meta.get("gmtoffset")
            if gmtoffset is None:
                gmtoffset = -18000
            session_date = None
            if last_ts:
                session_date = datetime.fromtimestamp(last_ts + gmtoffset, tz=timezone.utc).date().isoformat()
            return {
                "symbol": symbol,
                "price": round(price, 2) if price is not None else None,
                "chg_1d": round(chg_1d, 2),
                "turnover": int(round((price or 0) * (last_vol or 0))),
                "high_52w": round(high52, 2) if high52 else None,
                "dd_52w": round(dd52, 1) if dd52 is not None else None,
                "session_date": session_date,
            }
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(0.6)
    raise last_err if last_err else RuntimeError(f"fetch failed: {symbol}")


def _market_label(session_date_str, meta_now=None):
    if session_date_str:
        d = datetime.strptime(session_date_str, "%Y-%m-%d").date()
    else:
        d = datetime.now(ET).date()
    now_et = meta_now or datetime.now(ET)
    is_open = (
        d == now_et.date()
        and now_et.weekday() < 5
        and (9, 30) <= (now_et.hour, now_et.minute) < (16, 0)
    )
    label = f"미국 {d.month}/{d.day}({WEEKDAYS[d.weekday()]}) 정규장 {'진행 중' if is_open else '마감'}"
    return label, d.isoformat(), WEEKDAYS[d.weekday()]


def build(top_n=15, high_limit=40):
    all_symbols = [sym for _, sym in INDICES] + list(BIGTECH)
    for t in THEMES:
        all_symbols.extend(t["stocks"])
    all_symbols = list(dict.fromkeys(all_symbols))

    quotes = {}
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(fetch_chart, sym): sym for sym in all_symbols}
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            try:
                quotes[sym] = fut.result()
            except Exception as e:  # noqa: BLE001
                errors.append((sym, str(e)))
                quotes[sym] = {"symbol": sym, "price": None, "chg_1d": 0.0,
                               "turnover": 0, "high_52w": None, "dd_52w": None}

    def flags(q):
        dd = q.get("dd_52w")
        is_high = dd is not None and dd >= -1.0
        is_near = dd is not None and -5.0 <= dd < -1.0
        return is_high, is_near

    # 지수 5종
    indices_out = []
    for name, sym in INDICES:
        q = quotes.get(sym, {})
        indices_out.append({
            "name": name, "symbol": sym,
            "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
        })

    # 빅테크 9종목
    bigtech_out = []
    for sym in BIGTECH:
        q = quotes.get(sym, {})
        bigtech_out.append({
            "name": STOCK_NAMES.get(sym, sym), "ticker": sym,
            "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
        })

    # 회사 종목 맵(고유) + 대표 테마(첫 등장 순)
    unique = {}
    rep_theme = {}
    for t in THEMES:
        for sym in t["stocks"]:
            if sym not in unique:
                q = quotes.get(sym, {})
                is_high, is_near = flags(q)
                unique[sym] = {
                    "name": STOCK_NAMES.get(sym, sym), "ticker": sym,
                    "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
                    "turnover": q.get("turnover", 0),
                    "high_52w": q.get("high_52w"), "dd_52w": q.get("dd_52w"),
                    "is_high52": is_high, "is_near52": is_near,
                }
            if sym not in rep_theme:
                rep_theme[sym] = t["name"]

    themes_out = []
    up_themes = down_themes = 0
    for t in THEMES:
        stocks = [dict(unique[sym]) for sym in t["stocks"] if sym in unique]
        stocks.sort(key=lambda s: (s["chg_1d"], s["turnover"]), reverse=True)
        chgs = [s["chg_1d"] for s in stocks]
        avg = sum(chgs) / len(chgs) if chgs else 0.0
        if avg > 0:
            up_themes += 1
        elif avg < 0:
            down_themes += 1
        themes_out.append({
            "no": t["no"], "name": t["name"], "kr_themes": t["kr"],
            "avg_chg": round(avg, 2),
            "total_turnover": sum(s["turnover"] for s in stocks),
            "up_count": sum(1 for c in chgs if c > 0),
            "down_count": sum(1 for c in chgs if c < 0),
            "stocks": stocks,
        })

    top_gainers = []
    for sym, s in unique.items():
        if s["price"] is None:
            continue
        top_gainers.append({
            "name": s["name"], "ticker": sym, "theme": rep_theme.get(sym, ""),
            "chg_1d": s["chg_1d"], "price": s["price"], "turnover": s["turnover"],
        })
    top_gainers.sort(key=lambda x: (x["chg_1d"], x["turnover"]), reverse=True)
    top_gainers = top_gainers[:top_n]

    high_candidates = [s for s in unique.values() if (s["is_high52"] or s["is_near52"]) and s["price"] is not None]
    high_candidates.sort(key=lambda s: s["turnover"], reverse=True)
    high_list = []
    for s in high_candidates[:high_limit]:
        high_list.append({
            "name": s["name"], "ticker": s["ticker"], "theme": rep_theme.get(s["ticker"], ""),
            "price": s["price"], "chg_1d": s["chg_1d"], "turnover": s["turnover"],
            "high_52w": s["high_52w"], "dd_52w": s["dd_52w"],
            "is_high52": s["is_high52"], "is_near52": s["is_near52"],
        })
    high52_count = sum(1 for s in unique.values() if s["is_high52"])
    near52_count = sum(1 for s in unique.values() if s["is_near52"])

    # 정규장 거래일은 S&P500(^GSPC) 일봉 기준 — 원/달러(KRW=X)는 24시간 거래라 제외
    session_date = quotes.get("^GSPC", {}).get("session_date")
    if not session_date:
        session_dates = [q.get("session_date") for sym, q in quotes.items() if sym != "KRW=X" and q.get("session_date")]
        session_date = max(session_dates) if session_dates else None
    market_label, trade_date, weekday = _market_label(session_date)
    now_kst = datetime.now(KST)

    payload = {
        "as_of": now_kst.strftime("%m/%d %H:%M"),
        "generated_at": now_kst.isoformat(timespec="seconds"),
        "trade_date": trade_date,
        "weekday": weekday,
        "market_label": market_label,
        "indices": indices_out,
        "bigtech": bigtech_out,
        "themes": themes_out,
        "up_themes_count": up_themes,
        "down_themes_count": down_themes,
        "top_gainers": top_gainers,
        "high52_list": high_list,
        "high52_count": high52_count,
        "near52_count": near52_count,
    }
    return payload, errors


def main():
    payload, errors = build()
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(OUT_PATH)
    print(
        f"Updated {OUT_PATH} ({size:,} bytes) at {payload['as_of']} · {payload['market_label']} · "
        f"themes {len(payload['themes'])} (up {payload['up_themes_count']}/down {payload['down_themes_count']}) · "
        f"top1 {payload['top_gainers'][0]['name'] if payload['top_gainers'] else '-'} "
        f"{payload['top_gainers'][0]['chg_1d'] if payload['top_gainers'] else ''}% · "
        f"high52 {payload['high52_count']} / near {payload['near52_count']} · errors {len(errors)}"
    )
    if errors:
        print("ERRORS:", "; ".join(f"{s}: {e}" for s, e in errors))
    return payload, errors


if __name__ == "__main__":
    main()
