#!/usr/bin/env python3
"""📡 증시 레이더 — 시장경보 종목(투자경고·투자위험·단기과열) 빌더.

출처
  - 종목 목록·지정일: 한국거래소 정보데이터시스템(data.krx.co.kr) 공개 JSON
      · 투자경고종목 현황  dbms/MDC/STAT/issue/MDCSTAT23101
      · 투자위험종목 현황  dbms/MDC/STAT/issue/MDCSTAT23401
      · 단기과열종목 현황  dbms/MDC/STAT/issue/MDCSTAT22501
  - 일봉(종가): 네이버 금융 수정주가 일봉 fchart.stock.naver.com
  - 현재가·등락률: refresh_data.py의 quotes(야후) 우선, 없으면 네이버 실시간 API

계산 기준(한국거래소 시장감시규정 제5조의3·시행세칙 제3조의3, 단기과열완화제도)
  - 투자경고(지정사유: 초단기·단기·중장기 급등, 투자주의 반복지정)
      지정일을 1일째로 세어 10거래일이 지나면 판정일(T)부터 매일 해제 여부를 판정.
      해제 요건은 T 종가가 ① T-5 종가 대비 60% 미만 ② T-15 종가 대비 100% 미만
      ③ 최근 15거래일 종가 중 최고가가 아닐 것(→ T-14..T-1 종가 최댓값 미만)을 모두 만족.
      통과하면 다음 매매거래일에 해제.
      → 해제 기준가 = min(T-5종가×1.6, T-15종가×2.0, T-14..T-1 종가 최댓값) (버림)
  - 투자위험: 지정일 하루 매매거래정지 → 재개일을 1일째로 세어 같은 요건으로 판정.
  - 단기과열(일반종목): 지정일 포함 3거래일 지정, 다음 매매거래일 자동 해제.
      마지막 날 종가가 '지정일 직전 매매거래일 종가×120%' 이상이면 3거래일 연장(1회).
      → 연장 기준가 = floor(지정일 직전 매매거래일 종가 × 1.2)
      종류주식(우선주) 등은 괴리율 요건으로 따로 관리되어 기준가를 산출하지 않는다.

캐시
  KRX 목록·지정일은 하루 단위로 market-alerts-cache.json에 캐시한다.
  · 같은 날 17:30 KST 이전 fetch를 재사용, 17:30 이후 첫 실행에서 한 번 새로 조회(장 마감 공시 반영)
  · 다음 날이 되면 다시 조회
  · --force 로 강제 갱신
  현재가·등락률·상태는 refresh_data.py 실행 때마다 최신 값으로 다시 계산한다.

사용법
    python3 build_market_alerts.py            # 단독 실행: 결과 요약 출력
    python3 build_market_alerts.py --force    # KRX 캐시 무시하고 새로 조회
    python3 build_market_alerts.py --dry-run  # 요약만, 파일 쓰기 없음
"""
import concurrent.futures
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(BASE_DIR, "market-alerts-cache.json")
BARS_CACHE_PATH = os.path.join(BASE_DIR, "market-alerts-bars.json")
DATA_PATH = os.path.join(BASE_DIR, "data.json")
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0"}

KRX_URL = "https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd"
KRX_BLD = {
    "warning": ("dbms/MDC/STAT/issue/MDCSTAT23101", "https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT231.jsp"),
    "danger": ("dbms/MDC/STAT/issue/MDCSTAT23401", "https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT234.jsp"),
    "short_term": ("dbms/MDC/STAT/issue/MDCSTAT22501", "https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT225.jsp"),
}

# 한국거래소 휴장일(주말 제외). 2026-12 ~ 2027년 주요 휴장일.
KRX_HOLIDAYS = {
    "2026-12-25", "2026-12-31",
    "2027-01-01",
    "2027-02-05", "2027-02-08",             # 설 연휴·대체공휴일
    "2027-03-01", "2027-05-05", "2027-05-13",
    "2027-06-03",                            # 지방선거(예정)
    "2027-08-16", "2027-09-14", "2027-09-15", "2027-09-16",
    "2027-10-04", "2027-10-11", "2027-12-27", "2027-12-31",
}

WD_KO = ["월", "화", "수", "목", "금", "토", "일"]
NOTE = ("해제 가까운 순 · 투자경고·위험은 판정일 종가가 해제 기준가 미만이면 다음 거래일 해제 · "
        "단기과열은 마지막 날 종가가 연장 기준가 이상이면 3일 연장 · "
        "날짜와 기준가는 직접 계산한 값이라 거래소 발표와 다를 수 있음")


# ─────────────────────────── 거래일 계산 ───────────────────────────
def is_trading_day(d):
    return d.weekday() < 5 and d.isoformat() not in KRX_HOLIDAYS


def next_trading_day(d, n=1):
    """d 다음의 매매거래일 n번째."""
    cur = d
    cnt = 0
    for _ in range(400):
        cur = cur + timedelta(days=1)
        if is_trading_day(cur):
            cnt += 1
            if cnt == n:
                return cur
    raise ValueError("trading day overflow")


def kth_trading_day(start, k):
    """start를 1일째로 세어 k번째 매매거래일."""
    if not is_trading_day(start):
        start = next_trading_day(start)
    cur = start
    for _ in range(k - 1):
        cur = next_trading_day(cur)
    return cur


def label_date(d):
    return d.strftime("%m.%d") + f"({WD_KO[d.weekday()]})"


# ─────────────────────────── KRX 조회 ───────────────────────────
def _krx_post(kind, trd_dd):
    bld, referer = KRX_BLD[kind]
    body = urllib.parse.urlencode({
        "bld": bld, "locale": "ko_KR", "mktId": "ALL", "trdDd": trd_dd,
        "money": "1", "csvxls_isNo": "false",
    }).encode("utf-8")
    req = urllib.request.Request(KRX_URL, data=body, headers={
        "User-Agent": "Mozilla/5.0",
        "Referer": referer,
        "Content-Type": "application/x-www-form-urlencoded",
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8")).get("output") or []


def fetch_krx_lists(trd_dd):
    out = {}
    for kind in ("warning", "danger", "short_term"):
        out[kind] = _krx_post(kind, trd_dd)
    return out


def _parse_krx_date(s):
    s = (s or "").strip().replace("/", "").replace("-", "").replace(".", "")
    if len(s) != 8 or not s.isdigit():
        return None
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def _norm_alert_rows(raw):
    rows = []
    for r in raw:
        code = str(r.get("ISU_CD") or "").strip()
        name = str(r.get("ISU_NM") or "").strip()
        if not code or not name:
            continue
        des = _parse_krx_date(r.get("DESIGN_DD"))
        rel = _parse_krx_date(r.get("RELEASE_DD") or r.get("RELEAS_DD"))
        rows.append({
            "code": code, "name": name, "market": (r.get("MKT_NM") or "").strip(),
            "designated": des.isoformat() if des else None,
            "krx_release": rel.isoformat() if rel else None,
            "close": _num(r.get("TDD_CLSPRC")), "chg_1d": _num(r.get("FLUC_RT")),
        })
    return rows


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


# ─────────────────────────── 일봉·현재가 ───────────────────────────
def fetch_bars(code, count=70, retries=2):
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={urllib.parse.quote(code)}&timeframe=day&count={count}&requestType=0"
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=12) as resp:
                text = resp.read().decode("euc-kr", errors="replace")
            bars = []
            for m in re.finditer(r'data="([^"]+)"', text):
                p = m.group(1).split("|")
                if len(p) < 5 or len(p[0]) != 8:
                    continue
                d = f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:8]}"
                bars.append({"date": d, "c": int(float(p[4])), "v": int(float(p[5])) if len(p) > 5 else None})
            bars.sort(key=lambda b: b["date"])
            return bars
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"fchart {code} failed: {last_err}")


def naver_quote(code):
    url = f"https://polling.finance.naver.com/api/realtime/domestic/stock/{urllib.parse.quote(code)}"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=8) as r:
        d = json.loads(r.read().decode("utf-8"))["datas"][0]
    px = _num(d.get("closePrice"))
    pct = _num(d.get("fluctuationsRatio"))
    return {"price": px, "chg_1d": pct}


# ─────────────────────────── 캐시 ───────────────────────────
def _load_cache():
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_fresh(cache, now):
    if not cache or not cache.get("fetched_at"):
        return False
    try:
        fetched = datetime.fromisoformat(cache["fetched_at"])
    except Exception:
        return False
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=KST)
    if fetched.astimezone(KST).date() != now.date():
        return False
    # 장 마감 공시(17:30 KST 이후) 전에 받은 캐시는 17:30 이후 첫 실행에서 한 번 더 새로 조회
    if now.hour * 60 + now.minute >= 17 * 60 + 30 and fetched.astimezone(KST).hour * 60 + fetched.astimezone(KST).minute < 17 * 60 + 30:
        return False
    return True


def get_krx_data(now, force=False, log=print):
    cache = _load_cache()
    if not force and _cache_fresh(cache, now):
        return cache, False
    # 기준일: 오늘(KST) 종가 이후면 오늘, 장 마감 전이면 직전 거래일.
    # 비거래일이거나 KRX에 당일 자료가 없으면 직전 거래일로 내려가며 조회
    trd_try = now.date()
    if now.hour * 60 + now.minute < 15 * 60 + 40:
        trd_try = trd_try - timedelta(days=1)
    for _ in range(6):
        if not is_trading_day(trd_try):
            trd_try = trd_try - timedelta(days=1)
            continue
        try:
            raw = fetch_krx_lists(trd_try.strftime("%Y%m%d"))
            if raw["warning"] or raw["danger"] or raw["short_term"]:
                data = {
                    "fetched_at": now.isoformat(timespec="seconds"),
                    "trd_dd": trd_try.strftime("%Y%m%d"),
                    "warning": _norm_alert_rows(raw["warning"]),
                    "danger": _norm_alert_rows(raw["danger"]),
                    "short_term": _norm_alert_rows(raw["short_term"]),
                }
                try:
                    with open(CACHE_PATH, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=1)
                except Exception as e:  # noqa: BLE001
                    log("market-alerts cache write failed:", e)
                return data, True
            log(f"KRX {trd_try} 시장경보 자료 없음 → 직전 거래일 재시도")
        except Exception as e:  # noqa: BLE001
            log(f"KRX {trd_try} 조회 실패: {e}")
        trd_try = trd_try - timedelta(days=1)
    if cache:
        log("KRX 조회 실패 → 기존 캐시 사용")
        return cache, False
    raise RuntimeError("KRX 시장경보 조회 실패, 캐시 없음")


# ─────────────────────────── 계산 ───────────────────────────
def is_preferred(name, code):
    """종류주식(우선주) 여부 — 이름이 우/우B/우C/2우… 로 끝나거나 코드 끝자리 규칙."""
    n = (name or "").strip()
    if re.search(r"(우|우B|우C|\d우B?)$", n):
        return True
    return False


def alert_threshold(closes, n):
    """판정일 T 직전까지 n개의 종가(closes[:n])로 T의 해제 기준가를 계산.
    T-5 종가×1.6, T-15 종가×2.0, T-14..T-1 종가 최댓값 중 최솟값(버림)."""
    if n < 15 or len(closes) < n:
        return None
    t5 = closes[n - 5]
    t15 = closes[n - 15]
    win = closes[n - 14:n]
    if not t5 or not t15 or not win:
        return None
    return int(math.floor(min(t5 * 1.6, t15 * 2.0, max(win))))


def _closed_bars(bars, now):
    """장중이면 오늘 봉(미확정)을 빼고 완료된 봉만."""
    if not bars:
        return bars
    today = now.date().isoformat()
    if bars[-1]["date"] == today and (now.hour, now.minute) < (15, 40):
        return bars[:-1]
    return bars


def _theme_map(themes):
    m = {}
    for t in themes or []:
        for s in t.get("stocks") or []:
            sym = str(s.get("symbol") or "")
            code = sym.split(".")[0]
            if len(code) == 6:
                m.setdefault(code, t.get("name") or "")
    return m


def _quote_map(quotes):
    out = {}
    for sym, q in (quotes or {}).items():
        code = str(sym).split(".")[0]
        if len(code) == 6 and (q or {}).get("price") is not None:
            out.setdefault(code, q)
    return out


def _load_bars_cache(as_of, codes, force=False, log=print):
    """일봉은 장 마감(기준일) 단위로 한 번만 받아 둔다. key: market-alerts-bars.json"""
    try:
        with open(BARS_CACHE_PATH, "r", encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    bars = {}
    if isinstance(cache, dict) and cache.get("as_of") == as_of and isinstance(cache.get("bars"), dict) and not force:
        bars = {c: cache["bars"].get(c) or [] for c in codes}
        missing = [c for c in codes if c not in cache["bars"]]
    else:
        cache = {"as_of": as_of, "bars": {}}
        missing = list(codes)
    if missing:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(fetch_bars, c): c for c in missing}
            for fut in concurrent.futures.as_completed(futs):
                c = futs[fut]
                try:
                    bars[c] = fut.result()
                except Exception as e:  # noqa: BLE001
                    bars[c] = bars.get(c) or []
                    log(f"일봉 조회 실패 {c}: {e}")
                cache["bars"][c] = bars[c]
        try:
            with open(BARS_CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            log("market-alerts bars cache write failed:", e)
    return bars


def build(quotes=None, themes=None, force=False, now=None, log=print):
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    krx, refreshed = get_krx_data(now, force=force, log=log)
    as_of = krx.get("trd_dd") or now.strftime("%Y%m%d")
    as_of_date = date(int(as_of[:4]), int(as_of[4:6]), int(as_of[6:8]))

    theme_of = _theme_map(themes)
    qmap = _quote_map(quotes)

    all_rows = krx.get("warning", []) + krx.get("danger", []) + krx.get("short_term", [])
    codes = sorted({r["code"] for r in all_rows})

    bars_by_code = _load_bars_cache(as_of, codes, force=force, log=log)

    live = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(naver_quote, c): c for c in codes}
        for fut in concurrent.futures.as_completed(futs):
            c = futs[fut]
            try:
                live[c] = fut.result()
            except Exception:
                live[c] = {}

    def price_of(row):
        # 현재가·등락률은 네이버 실시간 API 우선, 실패 시 refresh_data의 quotes(야후) → KRX 종가
        q = live.get(row["code"]) or {}
        if q.get("price") is None:
            q = qmap.get(row["code"]) or {}
        px = q.get("price")
        pct = q.get("chg_1d")
        if px is None:
            px = row.get("close")
        if pct is None:
            pct = row.get("chg_1d")
        return (int(round(px)) if px is not None else None,
                round(float(pct), 2) if pct is not None else None)

    # ── 투자경고 / 투자위험 ──
    def build_watch(raw_rows, level):
        out = []
        for r in raw_rows:
            code = r["code"]
            bars = _closed_bars(bars_by_code.get(code) or [], now)
            closes = [b["c"] for b in bars]
            halted = bool(bars) and bars[-1].get("v") == 0
            px, pct = price_of(r)
            des = _parse_krx_date(r.get("designated"))
            item = {
                "code": code, "name": r["name"], "market": r.get("market") or "",
                "theme": theme_of.get(code, ""),
                "price": px, "chg_1d": pct,
                "designated": r.get("designated"),
                "judge_date": None, "judge_label": None,
                "limit_price": None, "status": "확인 필요", "stage": None,
                "level": level,
            }
            if not des:
                out.append(item)
                continue
            # 투자위험은 지정일(매매거래정지일) 다음 거래일이 1일째
            start = next_trading_day(des) if level == "투자위험" else des
            j0 = kth_trading_day(start, 11)  # 지정일 1일째 → 10거래일 경과 다음 날(11번째)
            latest = date.fromisoformat(bars[-1]["date"]) if bars else as_of_date
            if latest < j0:
                J = j0
                n = len(closes) - 1           # 판정일이 미래 → 최근 종가(L) 기준 경계값
                item["stage"] = "심사 전"
                item["basis"] = "latest"
            else:
                J = next_trading_day(latest)
                n = len(closes)                 # 판정일 = 다음 거래일 → T-1 = 최근 종가
                item["stage"] = "심사 중"
                item["basis"] = "judge"
            item["judge_date"] = J.isoformat()
            item["judge_label"] = label_date(J)
            thr = alert_threshold(closes, n) if closes and not halted else None
            item["limit_price"] = thr
            if halted:
                item["note"] = "거래정지(최근 거래 없음)"
            if thr is None or px is None:
                item["status"] = "확인 필요"
            else:
                item["status"] = "충족" if px < thr else "미충족"
            out.append(item)
        out.sort(key=lambda x: (x.get("judge_date") or "9999", 1 if x.get("status") == "확인 필요" else 0, x.get("name") or ""))
        return out

    warning = build_watch(krx.get("warning", []), "투자경고")
    danger = build_watch(krx.get("danger", []), "투자위험")

    # ── 단기과열 ──
    st_main, st_other = [], []
    for r in krx.get("short_term", []):
        code = r["code"]
        bars = _closed_bars(bars_by_code.get(code) or [], now)
        px, pct = price_of(r)
        des = _parse_krx_date(r.get("designated"))
        rel = _parse_krx_date(r.get("krx_release"))
        preferred = is_preferred(r["name"], code)
        item = {
            "code": code, "name": r["name"], "market": r.get("market") or "",
            "theme": theme_of.get(code, ""),
            "price": px, "chg_1d": pct,
            "designated": r.get("designated"),
            "release_date": rel.isoformat() if rel else None,
            "release_label": label_date(rel) if rel else "-",
            "limit_price": None, "status": "확인 필요", "kind": "종류주식" if preferred else "보통주",
        }
        if preferred:
            item["note"] = "종류주식(괴리율 요건) — 120% 연장 기준가 미적용"
            st_other.append(item)
            continue
        if des and bars:
            prev_close = None
            des_key = des.isoformat()
            for b in reversed(bars):
                if b["date"] < des_key:
                    prev_close = b["c"]
                    break
            if prev_close:
                thr = int(math.floor(prev_close * 1.2))
                item["limit_price"] = thr
                if px is not None:
                    item["status"] = "기준 미만" if px < thr else "연장 우려"
        st_main.append(item)
    st_main.sort(key=lambda x: (x.get("release_date") or "9999", x.get("name") or ""))
    st_other.sort(key=lambda x: (x.get("release_date") or "9999", x.get("name") or ""))

    payload = {
        "as_of": as_of_date.isoformat(),
        "source": "한국거래소(KRX) 정보데이터시스템 · 네이버 금융 일봉",
        "time": now.strftime("%m.%d") + f"({WD_KO[now.weekday()]}) " + now.strftime("%H:%M"),
        "warning": warning,
        "danger": danger,
        "short_term": st_main,
        "short_term_other": st_other,
        "counts": {
            "warning": len(warning), "danger": len(danger),
            "short_term": len(st_main), "short_term_other": len(st_other),
        },
        "note": NOTE,
        "krx_refreshed": refreshed,
    }
    return payload


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    force = "--force" in argv
    dry = "--dry-run" in argv
    now = datetime.now(KST)
    payload = build(force=force, now=now)
    print(f"[시장경보] 기준일 {payload['as_of']} · KRX 새로 조회 {payload['krx_refreshed']}")
    for key, title in (("warning", "투자경고"), ("danger", "투자위험"), ("short_term", "단기과열"), ("short_term_other", "단기과열(종류주식)")):
        rows = payload.get(key) or []
        print(f" {title} {len(rows)}종목")
        for it in rows[:40]:
            print(f"   {it['code']} {it['name']:12s} {str(it.get('price')):>8s} {it.get('status')} "
                  f"판정 {it.get('judge_label') or it.get('release_label')} 기준가 {it.get('limit_price')}")
    if not dry:
        # data.json의 radar.market_alerts만 갱신(단독 실행 편의). refresh_data.py는 build()를 직접 호출.
        try:
            with open(DATA_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("radar", {})["market_alerts"] = payload
            with open(DATA_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print("data.json radar.market_alerts 갱신")
        except Exception as e:  # noqa: BLE001
            print("data.json 갱신 실패:", e)
    return payload


if __name__ == "__main__":
    main()
