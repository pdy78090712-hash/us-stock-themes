#!/usr/bin/env python3
"""키움증권(영웅문) 관심종목 그룹 → kiwoom-watchlist.json 동기화 스크립트.

- 그룹 목록/구성: 키움 REST API
    국내  ka01300 (그룹 리스트) / ka01301 (그룹 상세)  POST /api/dostk/watchlist
    미국  usa20200 (그룹 리스트) / usa20201 (그룹 상세) POST /api/us/watchlist
    국내 종목명: ka10099 (종목정보 리스트)
- 현재가·등락률: 네이버 실시간 폴링 API(국내, 배치)와 야후 파이낸스(미국)
  (ka10095 관심종목정보요청은 단일 코드만 응답하고 콤마 배치는 빈 행을 돌려줘서
  999개 종목을 0.22초 간격으로 하나씩 부르면 220초가 걸려 배치 가격은 네이버로 보강한다.)
- 그룹 구성은 1시간 캐시하고(--force 면 전체 재조회), 평소 실행은 가격만 빠르게 갱신한다.
- 인증키·토큰·계좌번호는 어떤 파일에도 저장하지 않는다. (환경변수만 사용)

사용:
    python3 build_kiwoom_watchlist.py            # 1시간 캐시 + 가격 갱신
    python3 build_kiwoom_watchlist.py --force    # 그룹·이름·가격 전체 재조회
    python3 build_kiwoom_watchlist.py --prices   # 가격만 갱신
"""
import concurrent.futures
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, "kiwoom-watchlist.json")
KST = timezone(timedelta(hours=9))

BASE = "https://api.kiwoom.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
GROUPS_TTL = 3600
API_SLEEP = 0.22
KR_CHUNK = 40

# 이미 시세판 미국 테마에 한글 이름이 있는 종목 + 관심종목에 보이는 주요 미국 종목
US_KO_NAMES = {
    "NVDA": "엔비디아", "MU": "마이크론", "AVGO": "브로드컴", "AMD": "AMD", "TSM": "TSMC",
    "MSFT": "마이크로소프트", "GOOGL": "알파벳", "GOOG": "알파벳", "PLTR": "팔란티어", "ORCL": "오라클",
    "PANW": "팔로알토 네트웍스", "CRWD": "크라우드스트라이크", "FTNT": "포티넷", "VST": "비스트라",
    "CEG": "컨스텔레이션 에너지", "OKLO": "오클로", "VRT": "버티브", "TSLA": "테슬라",
    "ISRG": "인튜이티브 서지컬", "SYM": "심보틱", "IONQ": "아이온큐", "RGTI": "리제티 컴퓨팅",
    "LLY": "일라이 릴리", "TEM": "템퍼스 AI", "META": "메타", "AMZN": "아마존", "NFLX": "넷플릭스",
    "JPM": "JP모건", "JNJ": "존슨앤드존슨", "MRK": "머크", "PFE": "화이자", "WMT": "월마트",
    "XOM": "엑슨모빌", "UNH": "유나이티드헬스", "BRKb": "버크셔해서웨이", "ALB": "앨버말",
    "LAC": "리튬 아메리카스", "LCID": "루시드", "NIO": "니오", "RIVN": "리비안",
    "SOXL": "SOXL(반도체 3X)", "SLDP": "솔리드파워", "MVST": "마이크로배스트", "CRCL": "서클",
    "SNDK": "샌디스크", "INTC": "인텔", "SKHY": "SK하이닉스(미국)", "SPCX": "스페이스X",
    "BATT": "BATT(배터리 ETF)", "TPST": "템퍼스트 테라퓨틱스", "MRNA": "모더나",
}


def _kst_now_str():
    return datetime.now(KST).strftime("%m/%d %H:%M")


def _kiwoom_post(url, body, headers=None, timeout=15):
    hdrs = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json",
        "User-Agent": UA,
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return e.code, {"return_msg": f"HTTP {e.code}"}


def get_token():
    """au10001 접근토큰 발급. 사용자가 앱키·시크릿키를 서로 바꿔 저장해서
    정상 순서(앱키→appkey)로 실패하면(8001) 자동으로 바뀐 순서로 재시도한다.
    토큰 값은 저장·출력하지 않는다."""
    app = os.environ.get("KIWOOM_APPKEY", "").strip()
    sec = os.environ.get("KIWOOM_SECRETKEY", "").strip()
    if not app or not sec:
        raise RuntimeError("KIWOOM_APPKEY / KIWOOM_SECRETKEY 환경변수가 없습니다")
    for appkey, secretkey in ((app, sec), (sec, app)):
        st, d = _kiwoom_post(BASE + "/oauth2/token", {
            "grant_type": "client_credentials", "appkey": appkey, "secretkey": secretkey,
        })
        if d.get("return_code") == 0 and d.get("token"):
            return d["token"]
        msg = str(d.get("return_msg") or "")
        if "8001" not in msg and "8002" not in msg:
            raise RuntimeError(f"토큰 발급 실패: {msg[:120]}")
    raise RuntimeError("토큰 발급 실패(8001): 앱키·시크릿키 확인 필요")


class Kiwoom:
    def __init__(self):
        self.token = get_token()

    def call(self, path, api_id, body):
        time.sleep(API_SLEEP)
        st, d = _kiwoom_post(BASE + path, body, {
            "authorization": f"Bearer {self.token}", "api-id": api_id,
        })
        if not isinstance(d, dict) or d.get("return_code") not in (0, None):
            msg = str(d.get("return_msg") if isinstance(d, dict) else d)[:150]
            raise RuntimeError(f"{api_id} 오류: {msg}")
        return d

    def kr_group_list(self):
        d = self.call("/api/dostk/watchlist", "ka01300", {})
        return [(str(g.get("gcod", "")), str(g.get("name", "")).strip()) for g in d.get("nofi") or [] if g.get("gcod")]

    def kr_group_codes(self, gcod):
        d = self.call("/api/dostk/watchlist", "ka01301", {"arn_grp_id": gcod})
        codes = []
        for x in d.get("nofj") or []:
            c = str(x.get("cod2") or "").strip()
            if c and c != "BLANK":
                codes.append(c)
        return list(dict.fromkeys(codes))

    def us_group_list(self):
        d = self.call("/api/us/watchlist", "usa20200", {})
        return [(str(g.get("gcod", "")), str(g.get("name", "")).strip()) for g in d.get("nofi") or [] if g.get("gcod")]

    def us_group_codes(self, gcod):
        d = self.call("/api/us/watchlist", "usa20201", {"arn_grp_id": gcod})
        out = []
        for x in d.get("nofj") or []:
            c = str(x.get("cod2") or "").strip()
            if c and c != "BLANK":
                out.append((c, str(x.get("stex_tp") or "").strip()))
        seen, uniq = set(), []
        for c, ex in out:
            if c in seen:
                continue
            seen.add(c)
            uniq.append((c, ex))
        return uniq

    def kr_names(self):
        names = {}
        for mkt in ("0", "10"):
            d = self.call("/api/dostk/stkinfo", "ka10099", {"mrkt_tp": mkt})
            for it in d.get("list") or []:
                code = str(it.get("code") or "").strip()
                nm = str(it.get("name") or "").strip()
                if code and nm:
                    names[code] = nm
        return names


def _get_json(url, timeout=8, encoding="utf-8"):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode(encoding, "replace"))


def fetch_kr_prices(codes):
    """네이버 실시간 폴링(국내). rf: 1·2 상승, 4·5 하락, 3 보합. 40개씩 병렬 배치."""
    out = {}
    codes = [c for c in codes if c and not c.startswith("_")]
    chunks = [codes[i:i + KR_CHUNK] for i in range(0, len(codes), KR_CHUNK)]

    def _one(chunk):
        res = {}
        url = "https://polling.finance.naver.com/api/realtime?query=SERVICE_ITEM:" + ",".join(chunk)
        try:
            j = _get_json(url, timeout=8, encoding="euc-kr")
            datas = (((j.get("result") or {}).get("areas") or [{}])[0]).get("datas") or []
        except Exception as e:  # noqa: BLE001
            print(f"  naver chunk failed ({len(chunk)} codes): {e}")
            return res
        for d in datas:
            cd = str(d.get("cd") or "").strip()
            px = d.get("nv")
            if not cd or px is None:
                continue
            rf = str(d.get("rf") or "")
            try:
                rate = float(d.get("cr") or 0)
            except Exception:
                rate = 0.0
            sign = -1 if rf in ("4", "5") else (1 if rf in ("1", "2") else 0)
            try:
                px_val = int(round(float(px)))
            except Exception:
                continue
            res[cd] = {"price": px_val, "chg": round(sign * abs(rate), 2), "name": str(d.get("nm") or "").strip()}
        return res

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for part in ex.map(_one, chunks):
            out.update(part)
    return out


def _yahoo_one(sym):
    ysym = {"BRKb": "BRK-B"}.get(sym, sym)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ysym)}?interval=1d&range=5d"
    j = _get_json(url, timeout=6)
    res = j["chart"]["result"][0]
    meta = res["meta"]
    timestamps = res.get("timestamp") or []
    closes = (res.get("indicators", {}).get("quote", [{}])[0].get("close") or [])
    valid = [(t, float(c)) for t, c in zip(timestamps, closes) if c is not None]
    price = meta.get("regularMarketPrice") or (valid[-1][1] if valid else None)
    prev = None
    rmt = meta.get("regularMarketTime")
    off = meta.get("gmtoffset") or 0
    if valid and rmt is not None:
        try:
            rmt_date = datetime.fromtimestamp(rmt + off, tz=timezone.utc).date()
            last_date = datetime.fromtimestamp(valid[-1][0] + off, tz=timezone.utc).date()
            prev = valid[-1][1] if last_date < rmt_date else (valid[-2][1] if len(valid) >= 2 else None)
        except Exception:
            prev = None
    if prev is None and len(valid) >= 2:
        prev = valid[-2][1]
    if prev:
        chg = ((float(price) - float(prev)) / float(prev) * 100.0) if price is not None else 0.0
    elif meta.get("regularMarketChangePercent") is not None:
        chg = float(meta["regularMarketChangePercent"])
    else:
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        chg = ((float(price) - float(prev)) / float(prev) * 100.0) if (price is not None and prev) else 0.0
    return {
        "price": round(float(price), 2) if price is not None else None,
        "chg": round(chg, 2),
        "name_en": (meta.get("shortName") or meta.get("longName") or "").strip(),
    }


def fetch_us_prices(codes):
    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(_yahoo_one, c): c for c in codes}
        for fut in concurrent.futures.as_completed(futs):
            c = futs[fut]
            try:
                out[c] = fut.result()
            except Exception:  # noqa: BLE001
                continue
    return out


def fetch_kr_single_quotes(kiwoom, codes):
    """네이버 실시간 API가 시세를 주지 않는 코드(지수·선물 티커, 상장폐지 등)를
    ka10095 관심종목정보요청으로 하나씩 조회한다. (콤마 배치는 빈 행만 와서 단건 호출)"""
    out = {}
    for c in codes:
        try:
            d = kiwoom.call("/api/dostk/stkinfo", "ka10095", {"stk_cd": c})
        except Exception as e:  # noqa: BLE001
            print(f"  ka10095 실패 [{c}]: {e}")
            continue
        rows = d.get("atn_stk_infr") or []
        if not rows:
            continue
        r = rows[0]
        nm = str(r.get("stk_nm") or "").strip()
        cur = str(r.get("cur_prc") or "").strip()
        rt = str(r.get("flu_rt") or "").strip()
        if not nm or not cur:
            continue
        try:
            px = abs(float(cur.replace(",", "")))
            chg = float(rt.replace(",", "").replace("+", "")) if rt else 0.0
        except Exception:  # noqa: BLE001
            continue
        out[c] = {"name": nm, "price": px if "." in cur else int(round(px)), "chg": round(chg, 2)}
    return out


def _load_existing():
    try:
        with open(OUT_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and (d.get("kr_groups") or d.get("us_groups")):
            return d
    except Exception:  # noqa: BLE001
        pass
    return None


def _build_groups(kiwoom):
    kr_list = kiwoom.kr_group_list()
    kr_groups, kr_codes_all = [], []
    for gcod, name in kr_list:
        try:
            codes = kiwoom.kr_group_codes(gcod)
        except Exception as e:  # noqa: BLE001
            print(f"  ka01301 실패 [{gcod} {name}]: {e}")
            codes = []
        kr_groups.append({"id": gcod, "name": name, "codes": codes})
        kr_codes_all.extend(codes)
    kr_names = {}
    try:
        kr_names = kiwoom.kr_names()
    except Exception as e:  # noqa: BLE001
        print("  ka10099 실패:", e)

    us_list = kiwoom.us_group_list()
    us_groups, us_ex, us_codes_all = [], {}, []
    for gcod, name in us_list:
        try:
            pairs = kiwoom.us_group_codes(gcod)
        except Exception as e:  # noqa: BLE001
            print(f"  usa20201 실패 [{gcod} {name}]: {e}")
            pairs = []
        codes = [c for c, _ in pairs]
        for c, ex in pairs:
            if ex:
                us_ex.setdefault(c, ex)
        us_groups.append({"id": gcod, "name": name, "codes": codes})
        us_codes_all.extend(codes)

    return kr_groups, list(dict.fromkeys(kr_codes_all)), kr_names, us_groups, list(dict.fromkeys(us_codes_all)), us_ex


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    force = "--force" in argv
    prices_only = "--prices" in argv

    existing = _load_existing()
    now = time.time()
    groups_stale = (
        force or not existing
        or not existing.get("kr_groups")
        or (now - float(existing.get("groups_ts") or 0)) >= GROUPS_TTL
    )
    if prices_only:
        groups_stale = False
        if not existing:
            groups_stale = True

    kr_groups = us_groups = None
    kr_names = {}
    us_ex = {}
    groups_ts = (existing or {}).get("groups_ts") or now
    groups_synced_at = (existing or {}).get("groups_synced_at") or ""

    kw = None
    if groups_stale:
        try:
            kw = Kiwoom()
            kr_groups, kr_codes, kr_names, us_groups, us_codes, us_ex = _build_groups(kw)
            groups_ts = time.time()
            groups_synced_at = _kst_now_str()
            print(f"키움 그룹 동기화: 국내 {len(kr_groups)}개 / 미국 {len(us_groups)}개")
        except Exception as e:  # noqa: BLE001
            print("키움 그룹 동기화 실패 — 기존 kiwoom-watchlist.json 유지:", e)
            kw = None
            if not existing:
                return False
            kr_groups = existing.get("kr_groups") or []
            us_groups = existing.get("us_groups") or []

    if kr_groups is None:
        kr_groups = existing.get("kr_groups") or []
        us_groups = existing.get("us_groups") or []
        us_ex = {c: v.get("ex", "") for c, v in (existing.get("us") or {}).items() if v.get("ex")}

    prev_kr = (existing or {}).get("kr") or {}
    prev_us = (existing or {}).get("us") or {}

    kr_unique = list(dict.fromkeys(c for g in kr_groups for c in g.get("codes") or []))
    us_unique = list(dict.fromkeys(c for g in us_groups for c in g.get("codes") or []))
    us_ex = {**{c: v.get("ex", "") for c, v in prev_us.items() if v.get("ex")}, **us_ex}

    # 이름: 이전 값 → ka10099 → 네이버 종목명 순으로 보강
    kr_price_map = fetch_kr_prices(kr_unique)
    us_price_map = fetch_us_prices(us_unique)
    if kw is not None:
        missing = [c for c in kr_unique if c not in kr_price_map]
        if missing:
            extra = fetch_kr_single_quotes(kw, missing)
            for c, v in extra.items():
                kr_price_map[c] = {"price": v["price"], "chg": v["chg"], "name": v["name"]}
                kr_names.setdefault(c, v["name"])

    kr_out = {}
    missing_name = []
    for c in kr_unique:
        prev = prev_kr.get(c) or {}
        pm = kr_price_map.get(c) or {}
        name = kr_names.get(c) or pm.get("name") or prev.get("name") or ""
        if not name:
            missing_name.append(c)
        price = pm.get("price") if pm.get("price") is not None else prev.get("price")
        chg = pm.get("chg") if pm.get("price") is not None else prev.get("chg", 0.0)
        kr_out[c] = {"name": name or c, "price": price, "chg": chg}

    us_out = {}
    for c in us_unique:
        prev = prev_us.get(c) or {}
        pm = us_price_map.get(c) or {}
        name_en = pm.get("name_en") or prev.get("name_en") or ""
        name = US_KO_NAMES.get(c) or prev.get("name") or name_en or c
        price = pm.get("price") if pm.get("price") is not None else prev.get("price")
        chg = pm.get("chg") if pm.get("price") is not None else prev.get("chg", 0.0)
        us_out[c] = {"name": name, "name_en": name_en, "price": price, "chg": chg,
                     "ex": us_ex.get(c, prev.get("ex", ""))}

    kr_ok = sum(1 for v in kr_out.values() if v.get("price") is not None)
    us_ok = sum(1 for v in us_out.values() if v.get("price") is not None)
    if existing and kr_ok == 0 and us_ok == 0:
        print("가격을 하나도 받지 못해 기존 kiwoom-watchlist.json 유지")
        return False

    payload = {
        "synced_at": _kst_now_str(),
        "groups_synced_at": groups_synced_at,
        "groups_ts": int(groups_ts),
        "price_ts": int(time.time()),
        "stats": {
            "kr_groups": len(kr_groups), "us_groups": len(us_groups),
            "kr_unique": len(kr_unique), "us_unique": len(us_unique),
            "kr_links": sum(len(g.get("codes") or []) for g in kr_groups),
            "us_links": sum(len(g.get("codes") or []) for g in us_groups),
            "kr_priced": kr_ok, "us_priced": us_ok,
        },
        "kr_groups": kr_groups,
        "us_groups": us_groups,
        "kr": kr_out,
        "us": us_out,
    }
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, OUT_PATH)
    size = os.path.getsize(OUT_PATH)
    print(f"저장 {OUT_PATH} ({size:,} bytes) · 국내 그룹 {len(kr_groups)}·종목 {len(kr_unique)}(시세 {kr_ok}) · "
          f"미국 그룹 {len(us_groups)}·종목 {len(us_unique)}(시세 {us_ok}) · synced {payload['synced_at']}")
    if missing_name:
        print("  이름 없는 코드:", missing_name[:20])
    empty_groups = [g["name"] for g in kr_groups + us_groups if not (g.get("codes") or [])]
    if empty_groups:
        print("  빈 그룹:", empty_groups[:20])
    return True


if __name__ == "__main__":
    ok = main()
    sys.exit(0 if ok else 1)
