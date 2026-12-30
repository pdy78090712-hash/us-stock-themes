#!/usr/bin/env python3
"""국내 158종목 3강 타점(kr-3gang.json) 장 마감 리셋 스크립트.

네이버 금융 수정주가 일봉(fchart.stock.naver.com, EUC-KR) 260거래일을 받아
kr-3gang.json의 158종목 전체에 대해 전저점(p1/p2), 가유포(g1/g2), 120일선,
기준선120, 엔벨로프20 하단, 지표 밀집도, 이격률, 상태를 일봉 기준으로 다시 계산한다.
code / name / themes / 행 순서 / 키 구성은 기존 kr-3gang.json을 그대로 보존한다.

사용법:
    python3 build_kr_3gang.py            # 전체 계산 후 kr-3gang.json 갱신
    python3 build_kr_3gang.py --dry-run  # 파일은 쓰지 않고 결과 요약만 출력

단일 종목 조회·계산 실패 시에는 그 행의 기존 값을 유지하고 오류 목록을 출력한다.
"""
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KR3_PATH = os.path.join(BASE_DIR, "kr-3gang.json")
KST = timezone(timedelta(hours=9))

FCHART_URL = (
    "https://fchart.stock.naver.com/sise.nhn"
    "?symbol={code}&timeframe=day&count=260&requestType=0"
)
HEADERS = {"User-Agent": "Mozilla/5.0"}

# 기존 kr-3gang.json과 동일한 키 순서
KEY_ORDER = [
    "code", "name", "themes", "cur", "chg", "lane", "from_hi52",
    "p1_date", "p1", "g1", "dist_g1",
    "p2_date", "p2", "g2",
    "ma120", "kijun120", "env20_dn", "spread_pct", "near_inds_cnt", "status",
]

# 파동 스윙 저점 파라미터 (2026-12-28 원 산출 방식과 동일)
SWING_WINDOW = 5          # 좌우 5봉 로컬 저점(세세한 파동)
SWING_LOOKBACK = 135      # 최근 135거래일 범위에서 스윙 저점 탐색
NEAR_LOW_TOL = 1.03       # 현재가의 +3% 이내 저점까지 후보
DEDUPE_PCT = 0.03         # 3% 이내 중복 저점은 하나로 합침
GAYUPO_RATE = 0.95        # 전저점 -5% = 가유포
NEAR_IND_RATIO = 0.06     # 보조지표 근접 기준 ±6%
LANE_Q_RATIO = 0.88       # 최근 20일 고가 >= 52주 고가의 88% → 대형 차선(Q)

STATUS_ORDER = ["2번 가유포 도달", "2번 전저점 터치·이탈", "1번 가유포 도달", "1번 전저점 터치·이탈", "대기"]


def fetch_bars(code, retries=3):
    """네이버 금융 수정주가 일봉 260봉을 받아 [{date, o, h, l, c, v}]로 반환."""
    last_err = None
    for attempt in range(retries):
        try:
            url = FCHART_URL.format(code=code)
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read()
            text = raw.decode("euc-kr", errors="replace")
            # EUC-KR 문자 그대로 파싱하기 위해 encoding 선언(xml header)은 제거
            text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1).strip()
            root = ET.fromstring(text)
            bars = []
            for el in root.findall(".//item"):
                parts = (el.attrib.get("data") or "").split("|")
                if len(parts) < 6:
                    continue
                d = parts[0].strip()
                if len(d) != 8:
                    continue
                bars.append({
                    "date": f"{d[:4]}-{d[4:6]}-{d[6:8]}",
                    "o": int(float(parts[1])),
                    "h": int(float(parts[2])),
                    "l": int(float(parts[3])),
                    "c": int(float(parts[4])),
                    "v": int(float(parts[5])),
                })
            if len(bars) < 60:
                raise ValueError(f"insufficient bars: {len(bars)}")
            bars.sort(key=lambda b: b["date"])
            return bars
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < retries - 1:
                time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"fchart fetch failed: {last_err}")


def find_swing_lows(bars):
    """좌우 ±5봉 로컬 저점 목록(최근 135거래일, 최근 3봉은 제외)."""
    swing = []
    start = max(SWING_WINDOW, len(bars) - SWING_LOOKBACK)
    for i in range(start, len(bars) - 3):
        l = bars[i]["l"]
        lo = max(0, i - SWING_WINDOW)
        hi = min(len(bars), i + SWING_WINDOW + 1)
        if l == min(bars[j]["l"] for j in range(lo, hi)):
            swing.append((bars[i]["date"], l))
    return swing


def pick_prev_lows(bars, cur):
    """현재가(+3% 이내) 아래 유효 스윙 저점 중 최근 2개를 골라 높은 쪽=1번, 낮은 쪽=2번으로 정렬."""
    swing = find_swing_lows(bars)
    below = [sl for sl in swing if sl[1] <= cur * NEAR_LOW_TOL]
    picked = []
    for dt, lo in reversed(below):  # 최근 저점부터
        if not any(abs(lo - p[1]) / p[1] < DEDUPE_PCT for p in picked):
            picked.append((dt, lo))
        if len(picked) == 2:
            break
    picked.sort(key=lambda x: x[1], reverse=True)  # 높은 저점 = 1번, 낮은 저점 = 2번
    p1 = picked[0] if len(picked) >= 1 else (None, None)
    p2 = picked[1] if len(picked) >= 2 else (None, None)
    return p1, p2


def classify_status(cur, p1, g1, p2, g2):
    if g2 is not None and cur <= g2:
        return "2번 가유포 도달"
    if p2 is not None and cur <= p2:
        return "2번 전저점 터치·이탈"
    if g1 is not None and cur <= g1:
        return "1번 가유포 도달"
    if p1 is not None and cur <= p1:
        return "1번 전저점 터치·이탈"
    return "대기"


def analyze(row, bars):
    """한 종목을 일봉으로 재계산해 기존 스키마 행으로 반환."""
    cur = int(bars[-1]["c"])
    prev_c = int(bars[-2]["c"]) if len(bars) >= 2 else cur
    chg = round((cur - prev_c) / prev_c * 100, 2) if prev_c else 0.0

    closes = [b["c"] for b in bars]
    highs = [b["h"] for b in bars]
    lows = [b["l"] for b in bars]

    hi52 = max(highs)
    from_hi52 = round((cur - hi52) / hi52 * 100, 1) if hi52 else None
    hi20 = max(highs[-20:])
    lane = "대형(Q)" if hi20 >= hi52 * LANE_Q_RATIO else "미니(q)"

    n120 = min(120, len(bars))
    ma20 = sum(closes[-20:]) / 20
    ma120 = int(round(sum(closes[-n120:]) / n120))
    kijun120 = int(round((max(highs[-n120:]) + min(lows[-n120:])) / 2))
    env20_dn = int(round(ma20 * 0.80))

    inds = [ma120, kijun120, env20_dn]
    spread_pct = round((max(inds) - min(inds)) / min(inds) * 100, 1) if min(inds) > 0 else 999.0
    near_inds_cnt = sum(1 for x in inds if abs(cur - x) / cur <= NEAR_IND_RATIO)

    (p1_date, p1v), (p2_date, p2v) = pick_prev_lows(bars, cur)
    p1 = int(p1v) if p1v is not None else None
    p2 = int(p2v) if p2v is not None else None
    g1 = int(round(p1 * GAYUPO_RATE)) if p1 is not None else None
    g2 = int(round(p2 * GAYUPO_RATE)) if p2 is not None else None
    dist_g1 = round((cur - g1) / g1 * 100, 1) if g1 else None
    status = classify_status(cur, p1, g1, p2, g2)

    out = {
        "code": row.get("code"),
        "name": row.get("name"),
        "themes": row.get("themes"),
        "cur": cur,
        "chg": chg,
        "lane": lane,
        "from_hi52": from_hi52,
        "p1_date": p1_date,
        "p1": p1,
        "g1": g1,
        "dist_g1": dist_g1,
        "p2_date": p2_date,
        "p2": p2,
        "g2": g2,
        "ma120": ma120,
        "kijun120": kijun120,
        "env20_dn": env20_dn,
        "spread_pct": spread_pct,
        "near_inds_cnt": near_inds_cnt,
        "status": status,
    }
    return {k: out.get(k) for k in KEY_ORDER}


def build(dry_run=False):
    with open(KR3_PATH, "r", encoding="utf-8") as f:
        rows = json.load(f)
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("kr-3gang.json is empty or not a list")

    def work(row):
        code = str(row.get("code", "")).zfill(6)
        bars = fetch_bars(code)
        return analyze(row, bars), bars[-1]["date"]

    results = [None] * len(rows)
    errors = []
    latest_dates = Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(work, row): i for i, row in enumerate(rows)}
        for fut in concurrent.futures.as_completed(futs):
            i = futs[fut]
            row = rows[i]
            try:
                new_row, last_date = fut.result()
                results[i] = new_row
                latest_dates[last_date] += 1
            except Exception as e:  # noqa: BLE001
                errors.append((row.get("code"), row.get("name"), str(e)))
                results[i] = row  # 실패 시 기존 행 유지

    ok = len(rows) - len(errors)
    print(f"[build_kr_3gang] {datetime.now(KST).strftime('%Y-%m-%d %H:%M:%S KST')}")
    print(f"기준 일봉: {', '.join(f'{d}({n}종목)' for d, n in latest_dates.most_common(3))}")
    print(f"성공 {ok}/{len(rows)} · 실패 {len(errors)}")
    if errors:
        print("실패 종목(기존 값 유지):")
        for code, name, err in errors:
            print(f"  - {name}({code}): {err}")

    status_cnt = Counter(r.get("status") for r in results)
    lane_cnt = Counter(r.get("lane") for r in results)
    print("상태 분포: " + " · ".join(f"{s} {status_cnt.get(s, 0)}" for s in STATUS_ORDER))
    print(f"차선 분포: 대형(Q) {lane_cnt.get('대형(Q)', 0)} · 미니(q) {lane_cnt.get('미니(q)', 0)}")
    hot = [r for r in results if r.get("status") != "대기"]
    if hot:
        print("전저점/가유포 도달 종목:")
        for r in sorted(hot, key=lambda x: (STATUS_ORDER.index(x["status"]) if x["status"] in STATUS_ORDER else 9, x.get("dist_g1") or 999)):
            print(f"  [{r['status']}] {r['name']}({r['code']}) {r['cur']:,} | 1번 {r['p1']:,}→{r['g1']:,} | 2번 {r['p2'] if r['p2'] is None else format(r['p2'], ',')}→{r['g2'] if r['g2'] is None else format(r['g2'], ',')}")

    if not dry_run:
        tmp = KR3_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        os.replace(tmp, KR3_PATH)
        print(f"저장 완료: {KR3_PATH}")
    else:
        print("(--dry-run: 파일을 쓰지 않았습니다)")
    return results, errors


def main():
    dry_run = "--dry-run" in sys.argv[1:]
    _, errors = build(dry_run=dry_run)
    # 일부 종목만 실패한 경우에는 기존 값 유지로 정상 종료, 전체 실패면 비정상 종료
    with open(KR3_PATH, "r", encoding="utf-8") as f:
        total = len(json.load(f))
    if errors and len(errors) >= total:
        sys.exit(1)


if __name__ == "__main__":
    main()
