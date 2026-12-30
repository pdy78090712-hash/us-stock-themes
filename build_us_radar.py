#!/usr/bin/env python3
"""🇺🇸 미증시 레이더(us-radar.json) 생성 스크립트.

- Yahoo Finance 차트 API(range=1y, interval=1d)로 미국장 정규장 시세·등락률·거래대금(달러)·
  52주 최고가 대비 이격률을 병렬 수집해 지수 5종(+24시간 선물 3종), 빅테크 9종목, 미국 테마 12개,
  상승 상위 15, 52주 신고가·근접 리스트를 만든다.
- 네이버 금융 해외주식 API(`api.stock.naver.com/stock/{code}/basic`)의 `overMarketPriceInfo`로
  주간거래/데이마켓(`OVERNIGHT`) · 프리마켓(`PRE_MARKET`) · 애프터마켓(`AFTER_MARKET`) 시간외
  실시간 시세를 병렬 수집해 각 종목에 `ext_price`·`ext_chg`·`ext_session`·`ext_status`·
  `ext_time`·`ext_fresh`를 붙이고, payload 상단에 `ext_session_label`·`ext_active_count` 등
  현재 세션 요약을 넣는다.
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

# 24시간 거래되는 미국 지수 선물(주간거래·프리·정규·애프터 시간대 보조 표시용)
FUTURES = [
    ("S&P500 선물", "ES=F"),
    ("나스닥 선물", "NQ=F"),
    ("다우 선물", "YM=F"),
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

# 네이버 금융 해외주식 코드 — 2026-12-30 api.stock.naver.com/stock/{code}/basic 전수 검증
# (reutersCode 일치 + stockExchangeType.nationType == "USA"). 나스닥은 `.O`, NYSE는 무접미사 또는 `.K`.
NAVER_CODES = {
    "AAPL": "AAPL.O", "GOOGL": "GOOGL.O", "META": "META.O", "NVDA": "NVDA.O", "MU": "MU.O",
    "TSLA": "TSLA.O", "AMZN": "AMZN.O", "MSFT": "MSFT.O", "CRWV": "CRWV.O",
    "S": "S", "OKTA": "OKTA.O", "FTNT": "FTNT.O", "PANW": "PANW.O", "CRWD": "CRWD.O",
    "ZS": "ZS.O", "NET": "NET",
    "IONQ": "IONQ.K", "ARQQ": "ARQQ.O", "RGTI": "RGTI.O", "QBTS": "QBTS.O",
    "QUBT": "QUBT.O", "LAES": "LAES.O",
    "MRNA": "MRNA.O", "REGN": "REGN.O", "AMGN": "AMGN.O", "LLY": "LLY", "NVO": "NVO",
    "VKTX": "VKTX.O", "VRTX": "VRTX.O",
    "COP": "COP", "CVX": "CVX", "XOM": "XOM", "SLB": "SLB", "OXY": "OXY",
    "SPOT": "SPOT.K", "RBLX": "RBLX.K", "DIS": "DIS", "U": "U", "NFLX": "NFLX.O",
    "MCD": "MCD", "COST": "COST.O", "WMT": "WMT.O", "SBUX": "SBUX.O", "HD": "HD", "TGT": "TGT",
    "PLTR": "PLTR.O", "NOW": "NOW", "SNOW": "SNOW.K", "CRM": "CRM", "DDOG": "DDOG.O",
    "ADBE": "ADBE.O",
    "XPEV": "XPEV.K", "RIVN": "RIVN.O", "LI": "LI.O", "NIO": "NIO", "LCID": "LCID.O",
    "AMD": "AMD.O", "AVGO": "AVGO.O", "TSM": "TSM", "ASML": "ASML.O", "QCOM": "QCOM.O",
    "INTC": "INTC.O", "ARM": "ARM.O",
    "ORCL": "ORCL.K", "VRT": "VRT", "CEG": "CEG.O", "VST": "VST", "SMR": "SMR",
    "OKLO": "OKLO.K", "ETN": "ETN", "GEV": "GEV",
    "RKLB": "RKLB.O", "ASTS": "ASTS.O", "LMT": "LMT", "JOBY": "JOBY.K", "KTOS": "KTOS.O",
}

# 시간외 세션 한글 이름 (네이버 overMarketPriceInfo.tradingSessionType 기준)
EXT_SESSION_KR = {
    "OVERNIGHT": "주간거래",
    "PRE_MARKET": "프리마켓",
    "AFTER_MARKET": "애프터마켓",
    "REGULAR": "정규장",
}

# 세션별 스냅샷 슬롯(정규장은 본문 데이터 자체가 정규장 스냅샷)
SESSION_KEYS = ["OVERNIGHT", "PRE_MARKET", "AFTER_MARKET"]
SESSION_META = {
    "OVERNIGHT": {"name": "주간거래", "hours_kst": "10:00~18:00"},
    "PRE_MARKET": {"name": "프리마켓", "hours_kst": "18:00~23:30"},
    "AFTER_MARKET": {"name": "애프터마켓", "hours_kst": "06:00~10:00"},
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
            gmtoffset = meta.get("gmtoffset")
            if gmtoffset is None:
                gmtoffset = -18000
            # 최신 거래일 봉이 아직 없으면(None) 마지막 봉 종가가 직전 거래일 종가다.
            prev = None
            rmt = meta.get("regularMarketTime")
            if rmt is not None and last_ts is not None:
                try:
                    rmt_date = datetime.fromtimestamp(rmt + gmtoffset, tz=timezone.utc).date()
                    last_date = datetime.fromtimestamp(last_ts + gmtoffset, tz=timezone.utc).date()
                    if last_date < rmt_date:
                        prev = last_close
                    elif len(valid) >= 2:
                        prev = valid[-2][1]
                except Exception:
                    prev = None
            if prev is None:
                if len(valid) >= 2:
                    prev = valid[-2][1]
                elif meta.get("regularMarketChangePercent") is not None:
                    prev = price / (1.0 + float(meta["regularMarketChangePercent"]) / 100.0) if price else None
                else:
                    prev = meta.get("chartPreviousClose")
            chg_1d = ((price - prev) / prev * 100.0) if (price and prev) else 0.0
            high52 = meta.get("fiftyTwoWeekHigh")
            if not high52:
                hs = [h for _, _, _, h in valid if h is not None]
                high52 = max(hs) if hs else None
            high52 = float(high52) if high52 else None
            dd52 = ((price - high52) / high52 * 100.0) if (price and high52) else None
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


def _to_float(v):
    if v is None:
        return None
    try:
        return float(str(v).replace(",", ""))
    except Exception:  # noqa: BLE001
        return None


def fetch_naver_ext(ticker):
    """네이버 해외주식 API에서 시간외(주간거래/프리/애프터) 실시간 시세를 가져온다.

    반환: dict(ext_price, ext_chg, ext_session, ext_status, ext_time, _ext_dt) 또는 {} (데이터 없음),
          실패 시 None.
    """
    code = NAVER_CODES.get(ticker)
    if not code:
        return None
    url = f"https://api.stock.naver.com/stock/{urllib.parse.quote(code)}/basic"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Referer": "https://m.stock.naver.com/",
    })
    last_err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            o = d.get("overMarketPriceInfo") or {}
            if not o:
                return {}
            price = _to_float(o.get("overPriceRaw") if o.get("overPriceRaw") is not None else o.get("overPrice"))
            if price is None:
                return {}
            chg = o.get("fluctuationsRatioRaw")
            if chg in (None, ""):
                chg = o.get("fluctuationsRatio")
            chg = _to_float(chg)
            session = o.get("tradingSessionType")
            status = o.get("overMarketStatus")
            traded_at = o.get("localTradedAt")
            ext_dt = None
            if traded_at:
                try:
                    ext_dt = datetime.fromisoformat(str(traded_at)).astimezone(KST)
                except Exception:  # noqa: BLE001
                    ext_dt = None
            return {
                "ext_price": round(price, 2),
                "ext_chg": round(chg, 2) if chg is not None else None,
                "ext_session": session,
                "ext_status": status,
                "ext_time": ext_dt.strftime("%m/%d %H:%M") if ext_dt else None,
                "_ext_dt": ext_dt,
            }
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(0.4)
    # 실패는 조용히 None으로 두어 전체 빌드가 깨지지 않게 한다
    return None


def _no_ext():
    return {
        "ext_price": None, "ext_chg": None, "ext_session": None,
        "ext_status": None, "ext_time": None, "ext_fresh": False,
    }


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
    return label, d.isoformat(), WEEKDAYS[d.weekday()], ("OPEN" if is_open else "CLOSE")


def _regular_close_kst(trade_date_str):
    """정규장(16:00 ET) 마감 시각을 KST aware datetime으로."""
    if not trade_date_str:
        return None
    try:
        d = datetime.strptime(trade_date_str, "%Y-%m-%d").date()
        close_et = datetime(d.year, d.month, d.day, 16, 0, tzinfo=ET)
        return close_et.astimezone(KST)
    except Exception:  # noqa: BLE001
        return None


def _summarize_ext(ext_by_sym, trade_date_str):
    """현재 활성/최근 시간외 세션 요약과 종목별 ext_fresh 계산."""
    close_kst = _regular_close_kst(trade_date_str)
    fresh_items = []
    for sym, e in ext_by_sym.items():
        if not e:
            continue
        dt = e.get("_ext_dt")
        # 정규장 마감(16:00 ET) 이후에 체결된 시간외 시세만 "최신"으로 본다.
        # (정규장 진행 중 네이버가 REGULAR 세션을 OPEN으로 줄 때는 정규장 시세 자체가 최신)
        if e.get("ext_session") == "REGULAR":
            fresh = e.get("ext_status") == "OPEN"
        else:
            fresh = bool(dt and close_kst and dt > close_kst)
        e["ext_fresh"] = fresh
        if fresh:
            fresh_items.append(e)

    active = [e for e in fresh_items if e.get("ext_status") == "OPEN"]
    pool = active if active else fresh_items
    if pool:
        latest = max(pool, key=lambda e: e.get("_ext_dt") or datetime.min.replace(tzinfo=KST))
        session = latest.get("ext_session")
        status = "OPEN" if active else "CLOSE"
        name = EXT_SESSION_KR.get(session, session or "")
        label = f"{name} 진행 중" if status == "OPEN" else f"{name} 마감"
        latest_time = latest.get("ext_time") if latest.get("ext_session") == session else max(
            (e.get("ext_time") for e in fresh_items if e.get("ext_session") == session and e.get("ext_time")),
            default=None,
        )
    else:
        session = None
        status = "CLOSE"
        name = None
        label = "시간외 세션 마감"
        latest_time = None

    return {
        "ext_session_type": session,
        "ext_session_name": name,
        "ext_status": status,
        "ext_session_label": label,
        "ext_active_count": len(active),
        "ext_fresh_count": len(fresh_items),
        "ext_stock_count": sum(1 for e in ext_by_sym.values() if e and e.get("ext_price") is not None),
        "ext_as_of": latest_time,
    }


def _load_prev_snapshots():
    """기존 us-radar.json의 session_snapshots를 읽어 온다(없으면 빈 dict)."""
    try:
        with open(OUT_PATH, encoding="utf-8") as f:
            d = json.load(f)
        s = d.get("session_snapshots")
        return s if isinstance(s, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _merge_snapshots(prev, ext_map, ext_summary, stock_tickers, trade_date):
    """이전 session_snapshots를 이어받아 이번 실행의 신선한 시간외 시세로 해당 세션 슬롯을 갱신."""
    snaps = {}
    for sid in SESSION_KEYS:
        old = prev.get(sid) if isinstance(prev.get(sid), dict) else None
        if old and isinstance(old.get("stocks"), dict) and old["stocks"]:
            snaps[sid] = {
                "label": SESSION_META[sid]["name"],
                "hours_kst": SESSION_META[sid]["hours_kst"],
                "session_date": old.get("session_date"),
                "base_date": old.get("base_date"),
                "as_of": old.get("as_of"),
                "status": old.get("status") or "CLOSE",
                "source": old.get("source"),
                "seeded": bool(old.get("seeded")),
                "stocks": {k: dict(v) for k, v in old["stocks"].items()},
            }
    live_sid = ext_summary.get("ext_session_type")
    if ext_summary.get("ext_status") != "OPEN" or live_sid not in SESSION_KEYS:
        live_sid = None
    latest_time = {}
    for sym in stock_tickers:
        e = ext_map.get(sym)
        if not e or not e.get("ext_fresh"):
            continue
        sid = e.get("ext_session")
        if sid not in SESSION_KEYS:
            continue
        slot = snaps.get(sid)
        if slot is None:
            slot = {
                "label": SESSION_META[sid]["name"],
                "hours_kst": SESSION_META[sid]["hours_kst"],
                "session_date": None, "base_date": None, "as_of": None,
                "status": "OPEN", "source": "naver", "seeded": False, "stocks": {},
            }
            snaps[sid] = slot
        slot["stocks"][sym] = {
            "price": e.get("ext_price"),
            "chg": e.get("ext_chg"),
            "time": e.get("ext_time"),
            "status": "OPEN" if sid == live_sid else "CLOSE",
        }
        slot["source"] = "naver"
        slot["seeded"] = False
        edt = e.get("_ext_dt")
        if edt is not None:
            # 주간거래(오버나이트)는 한국 날짜, 프리·애프터는 미국 날짜 기준
            slot["session_date"] = edt.astimezone(KST if sid == "OVERNIGHT" else ET).date().isoformat()
        if sid == "OVERNIGHT" and trade_date:
            slot["base_date"] = trade_date
        elif sid == "AFTER_MARKET" and slot.get("session_date"):
            slot["base_date"] = slot["session_date"]
        tm = e.get("ext_time")
        if tm and (not latest_time.get(sid) or tm > latest_time[sid]):
            latest_time[sid] = tm
    for sid, slot in snaps.items():
        if sid == live_sid:
            slot["status"] = "OPEN"
            if latest_time.get(sid):
                slot["as_of"] = latest_time[sid]
            for v in slot["stocks"].values():
                v["status"] = "OPEN"
        else:
            slot["status"] = "CLOSE"
            for v in slot["stocks"].values():
                v["status"] = "CLOSE"
    return snaps


def fetch_yahoo_session_bars(symbol):
    """Yahoo 5분봉(프리·애프터 포함, 5일)에서 날짜별 PRE/REG/AFTER 마지막 체결가를 뽑는다."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{urllib.parse.quote(symbol)}?range=5d&interval=5m&includePrePost=true"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            res = payload["chart"]["result"][0]
            ts = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            closes = q.get("close") or []
            days = {}
            for i, t in enumerate(ts):
                c = closes[i] if i < len(closes) else None
                if c is None:
                    continue
                dt = datetime.fromtimestamp(t, ET)
                minutes = dt.hour * 60 + dt.minute
                if minutes < 570:
                    s = "PRE"
                elif minutes < 960:
                    s = "REG"
                else:
                    s = "AFTER"
                d = days.setdefault(dt.date().isoformat(), {})
                prev_bar = d.get(s)
                if prev_bar is None or dt > prev_bar[0]:
                    d[s] = (dt, float(c))
            return days
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    return {}


def _seed_snapshots(snaps, stock_tickers, reg_prices):
    """PRE_MARKET / AFTER_MARKET 슬롯이 비어 있으면 직전 거래일 Yahoo 5분봉으로 한 번 시드한다."""
    need = [sid for sid in ("PRE_MARKET", "AFTER_MARKET")
            if not (snaps.get(sid) and snaps[sid].get("stocks"))]
    if not need:
        return snaps, 0
    bars_by_sym = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(fetch_yahoo_session_bars, t): t for t in stock_tickers}
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            try:
                bars_by_sym[sym] = fut.result() or {}
            except Exception:  # noqa: BLE001
                bars_by_sym[sym] = {}
    dates = sorted({d for b in bars_by_sym.values() for d, v in b.items() if v.get("REG")})
    if len(dates) < 2:
        return snaps, 0
    last_date, prev_date = dates[-1], dates[-2]
    seeded = 0
    for sid in need:
        src = "AFTER" if sid == "AFTER_MARKET" else "PRE"
        slot = {
            "label": SESSION_META[sid]["name"],
            "hours_kst": SESSION_META[sid]["hours_kst"],
            "session_date": last_date,
            "base_date": last_date if sid == "AFTER_MARKET" else prev_date,
            "as_of": None, "status": "CLOSE", "source": "yahoo", "seeded": True, "stocks": {},
        }
        for sym in stock_tickers:
            days = bars_by_sym.get(sym) or {}
            cur = (days.get(last_date) or {}).get(src)
            if not cur:
                continue
            if sid == "AFTER_MARKET":
                base = reg_prices.get(sym)
                if not base:
                    rb = (days.get(last_date) or {}).get("REG")
                    base = rb[1] if rb else None
            else:
                rb = (days.get(prev_date) or {}).get("REG")
                base = rb[1] if rb else None
            if not base:
                continue
            dt, price = cur
            chg = (price - base) / base * 100.0
            tm = dt.astimezone(KST).strftime("%m/%d %H:%M")
            slot["stocks"][sym] = {
                "price": round(price, 2), "chg": round(chg, 2), "time": tm, "status": "CLOSE",
            }
            if not slot["as_of"] or tm > slot["as_of"]:
                slot["as_of"] = tm
        if slot["stocks"]:
            snaps[sid] = slot
            seeded += len(slot["stocks"])
    return snaps, seeded


def build(top_n=15, high_limit=40):
    all_symbols = [sym for _, sym in INDICES] + [sym for _, sym in FUTURES] + list(BIGTECH)
    for t in THEMES:
        all_symbols.extend(t["stocks"])
    all_symbols = list(dict.fromkeys(all_symbols))

    stock_tickers = list(dict.fromkeys(list(BIGTECH) + [s for t in THEMES for s in t["stocks"]]))

    quotes = {}
    ext_map = {}
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(fetch_chart, sym): ("chart", sym) for sym in all_symbols}
        futs.update({ex.submit(fetch_naver_ext, tk): ("ext", tk) for tk in stock_tickers})
        for fut in concurrent.futures.as_completed(futs):
            kind, sym = futs[fut]
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001
                res = None
                errors.append((sym, str(e)))
            if kind == "chart":
                if res is None:
                    quotes[sym] = {"symbol": sym, "price": None, "chg_1d": 0.0,
                                   "turnover": 0, "high_52w": None, "dd_52w": None}
                else:
                    quotes[sym] = res
            else:
                if isinstance(res, dict):
                    ext_map[sym] = res
                else:
                    if res is None:
                        errors.append((sym, "naver ext failed"))
                    ext_map[sym] = None

    def flags(q):
        dd = q.get("dd_52w")
        is_high = dd is not None and dd >= -1.0
        is_near = dd is not None and -5.0 <= dd < -1.0
        return is_high, is_near

    # 정규장 거래일은 S&P500(^GSPC) 일봉 기준 — 원/달러(KRW=X)는 24시간 거래라 제외
    session_date = quotes.get("^GSPC", {}).get("session_date")
    if not session_date:
        session_dates = [q.get("session_date") for sym, q in quotes.items() if sym != "KRW=X" and q.get("session_date")]
        session_date = max(session_dates) if session_dates else None
    market_label, trade_date, weekday, regular_status = _market_label(session_date)

    ext_summary = _summarize_ext(ext_map, session_date)

    now_kst = datetime.now(KST)
    prev_snaps = _load_prev_snapshots()
    session_snapshots = _merge_snapshots(prev_snaps, ext_map, ext_summary, stock_tickers, session_date)
    session_snapshots, seeded_count = _seed_snapshots(
        session_snapshots, stock_tickers, {sym: q.get("price") for sym, q in quotes.items()}
    )

    def ext_fields(sym):
        e = ext_map.get(sym)
        if not e:
            return _no_ext()
        return {
            "ext_price": e.get("ext_price"),
            "ext_chg": e.get("ext_chg"),
            "ext_session": e.get("ext_session"),
            "ext_status": e.get("ext_status"),
            "ext_time": e.get("ext_time"),
            "ext_fresh": bool(e.get("ext_fresh")),
        }

    # 지수 5종
    indices_out = []
    for name, sym in INDICES:
        q = quotes.get(sym, {})
        indices_out.append({
            "name": name, "symbol": sym,
            "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
        })

    # 24시간 선물 3종
    futures_out = []
    for name, sym in FUTURES:
        q = quotes.get(sym, {})
        futures_out.append({
            "name": name, "symbol": sym,
            "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
        })

    # 빅테크 9종목
    bigtech_out = []
    for sym in BIGTECH:
        q = quotes.get(sym, {})
        item = {
            "name": STOCK_NAMES.get(sym, sym), "ticker": sym,
            "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
        }
        item.update(ext_fields(sym))
        bigtech_out.append(item)

    # 회사 종목 맵(고유) + 대표 테마(첫 등장 순)
    unique = {}
    rep_theme = {}
    for t in THEMES:
        for sym in t["stocks"]:
            if sym not in unique:
                q = quotes.get(sym, {})
                is_high, is_near = flags(q)
                item = {
                    "name": STOCK_NAMES.get(sym, sym), "ticker": sym,
                    "price": q.get("price"), "chg_1d": q.get("chg_1d", 0.0),
                    "turnover": q.get("turnover", 0),
                    "high_52w": q.get("high_52w"), "dd_52w": q.get("dd_52w"),
                    "is_high52": is_high, "is_near52": is_near,
                }
                item.update(ext_fields(sym))
                unique[sym] = item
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
        item = {
            "name": s["name"], "ticker": sym, "theme": rep_theme.get(sym, ""),
            "chg_1d": s["chg_1d"], "price": s["price"], "turnover": s["turnover"],
        }
        item.update(ext_fields(sym))
        top_gainers.append(item)
    top_gainers.sort(key=lambda x: (x["chg_1d"], x["turnover"]), reverse=True)
    top_gainers = top_gainers[:top_n]

    high_candidates = [s for s in unique.values() if (s["is_high52"] or s["is_near52"]) and s["price"] is not None]
    high_candidates.sort(key=lambda s: s["turnover"], reverse=True)
    high_list = []
    for s in high_candidates[:high_limit]:
        item = {
            "name": s["name"], "ticker": s["ticker"], "theme": rep_theme.get(s["ticker"], ""),
            "price": s["price"], "chg_1d": s["chg_1d"], "turnover": s["turnover"],
            "high_52w": s["high_52w"], "dd_52w": s["dd_52w"],
            "is_high52": s["is_high52"], "is_near52": s["is_near52"],
        }
        item.update(ext_fields(s["ticker"]))
        high_list.append(item)
    high52_count = sum(1 for s in unique.values() if s["is_high52"])
    near52_count = sum(1 for s in unique.values() if s["is_near52"])

    payload = {
        "as_of": now_kst.strftime("%m/%d %H:%M"),
        "generated_at": now_kst.isoformat(timespec="seconds"),
        "trade_date": trade_date,
        "weekday": weekday,
        "market_label": market_label,
        "regular_status": regular_status,
        "ext_session_label": ext_summary["ext_session_label"],
        "ext_session_type": ext_summary["ext_session_type"],
        "ext_session_name": ext_summary["ext_session_name"],
        "ext_status": ext_summary["ext_status"],
        "ext_active_count": ext_summary["ext_active_count"],
        "ext_fresh_count": ext_summary["ext_fresh_count"],
        "ext_stock_count": ext_summary["ext_stock_count"],
        "ext_as_of": ext_summary["ext_as_of"],
        "indices": indices_out,
        "futures": futures_out,
        "bigtech": bigtech_out,
        "themes": themes_out,
        "up_themes_count": up_themes,
        "down_themes_count": down_themes,
        "top_gainers": top_gainers,
        "high52_list": high_list,
        "high52_count": high52_count,
        "near52_count": near52_count,
        "session_snapshots": session_snapshots,
    }
    payload["_seeded_count"] = seeded_count
    return payload, errors


def main():
    payload, errors = build()
    seeded_count = payload.pop("_seeded_count", 0)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(OUT_PATH)
    snaps = payload.get("session_snapshots") or {}
    snap_txt = " · ".join(
        f"{sid} {len((snaps.get(sid) or {}).get('stocks') or {})}종목/{(snaps.get(sid) or {}).get('status', '-')}"
        + (f"@{snaps[sid].get('as_of')}" if snaps.get(sid) and snaps[sid].get("as_of") else "")
        for sid in SESSION_KEYS
    )
    print(f"session_snapshots: {snap_txt} · seeded {seeded_count}종목")
    print(
        f"Updated {OUT_PATH} ({size:,} bytes) at {payload['as_of']} · {payload['market_label']} · "
        f"{payload['ext_session_label']} (활성 {payload['ext_active_count']}/{payload['ext_stock_count']}종목, "
        f"신선 {payload['ext_fresh_count']}, 기준 {payload['ext_as_of']}) · "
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
