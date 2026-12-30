#!/usr/bin/env python3
"""한·미 주식 테마별 시세판 및 주요 뉴스 data.json 생성 스크립트."""
import concurrent.futures
import html as html_lib
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
KST = timezone(timedelta(hours=9))

INDICES = [
    {"symbol": "^KS11", "name": "코스피", "market": "KR"},
    {"symbol": "^KQ11", "name": "코스닥", "market": "KR"},
    {"symbol": "KOSPI_NIGHT", "name": "🌙 코스피200 야간선물", "market": "KR"},
    {"symbol": "KOSPI_DAY", "name": "☀️ 코스피200 주간선물", "market": "KR"},
    {"symbol": "^GSPC", "name": "S&P 500", "market": "US"},
    {"symbol": "^IXIC", "name": "나스닥", "market": "US"},
    {"symbol": "^SOX", "name": "필라델피아 반도체", "market": "US"},
    {"symbol": "KRW=X", "name": "원/달러", "market": "US"},
    {"symbol": "ES=F", "name": "🇺🇸 S&P500 미니선물", "market": "US"},
    {"symbol": "NQ=F", "name": "🇺🇸 나스닥100 미니선물", "market": "US"},
    {"symbol": "YM=F", "name": "🇺🇸 다우 미니선물", "market": "US"},
]

US_THEMES = [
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
]

KR_THEMES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kr_themes.json")
with open(KR_THEMES_PATH, "r", encoding="utf-8") as _f:
    THEMES = US_THEMES + json.load(_f)

CLOSING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "closing-reports.json")
AUDIO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio")
DOWNLOADS_DIR = "/workspace/downloads"
BRIEFING_RE = re.compile(r"^(morning|closing)-briefing-(\d{4}-\d{2}-\d{2})\.mp3$")
DEFAULT_SUMMARIES = {
    "2026-12-25_closing": {
        "title": "성탄절 저녁 증권 브리핑", "duration": "11:40",
        "highlights": ["연말 3거래일(12/28 배당·대주주 50억 기준일 → 12/29 배당락 → 12/30 폐장)", "중국 빅테크 서버 메모리 재협상 요구 & 미 수출통제법 세부 조항", "일본 도쿄 근원 CPI +3.1% · 닛케이225 -0.6% · 월가 2027 S&P500 전망"],
    },
    "2026-12-25_morning": {
        "title": "크리스마스 아침 증권 브리핑", "duration": "15:13",
        "highlights": ["트럼프 대중 반도체 수출통제법 서명 예고에 필라델피아 반도체(SOX) -0.90%", "중국 희토류 전면 수출금지 검토 보도 & 서버용 DDR5 현물가 급락 소식", "일본 도쿄 12월 CPI 발표 예고 및 SK하이닉스 배당·수급 체크"],
    },
    "2026-12-24_closing": {
        "title": "12월 24일 장 마감 브리핑", "duration": "12:10",
        "highlights": ["코스피 5,246.43(+0.44%) · SK하이닉스 1,178,000원(+0.08%) 마감", "SK하이닉스 13.4조 AI·반도체 펀드 출자 & 소부장(테스·제너셈) 강세", "미·중 무역 휴전 6개월 연장 및 우에다 BOJ 총재 추가 인상 시사"],
    },
    "2026-12-24_morning": {
        "title": "12월 24일 아침 증권 브리핑", "duration": "14:20",
        "highlights": ["뉴욕증시 반등(S&P500 +0.79%, 나스닥 +1.10%, SOX +1.08%)", "미·중 무역 휴전 6개월 연장 & 트럼프 수출통제법 서명 유보", "한국은행 12월 소비자동향조사(CCSI 102.0) 확인"],
    },
}


def load_briefings():
    summaries = dict(DEFAULT_SUMMARIES)
    sjson = os.path.join(DOWNLOADS_DIR, "briefing-summaries.json")
    if os.path.isfile(sjson):
        try:
            with open(sjson, "r", encoding="utf-8") as f:
                extra = json.load(f)
            if isinstance(extra, dict):
                summaries.update(extra)
        except Exception:
            pass
    items = []
    if os.path.isdir(AUDIO_DIR):
        for fname in os.listdir(AUDIO_DIR):
            m = BRIEFING_RE.match(fname)
            if not m:
                continue
            kind, date_str = m.group(1), m.group(2)
            bid = f"{date_str}_{kind}"
            meta = summaries.get(bid, {})
            kind_label = "아침 브리핑" if kind == "morning" else "장 마감 브리핑"
            items.append({
                "id": bid, "date": date_str, "kind": kind, "kind_label": kind_label,
                "title": meta.get("title", f"{date_str} {kind_label}"),
                "duration": meta.get("duration", ""),
                "highlights": meta.get("highlights", []),
                "filename": fname,
            })
    items.sort(key=lambda x: (x["date"], 1 if x["kind"] == "closing" else 0), reverse=True)
    return items


def load_closing_reports():
    """날짜별 장마감 시황정리 리포트(closing-reports.json)를 data.json에 실어 보낸다."""
    try:
        if os.path.isfile(CLOSING_PATH):
            with open(CLOSING_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("reports"), list):
                return data
            if isinstance(data, list):
                return {"updated": "", "reports": data}
    except Exception:
        pass
    return {"updated": "", "reports": []}


def _yahoo_chg_1d(meta, valid_bars, price):
    """야후 일봉에서 '직전 거래일 종가' 대비 1거래일 등락률(%)을 계산한다.

    range=5d 일봉은 최신 거래일 봉이 None이거나 아예 없을 때가 있다
    (예: ^KS11·^KQ11은 장 마감 뒤에도 최신 봉이 None, 국내 개별주는 봉 반영이 늦음).
    그 상태에서 closes[-2]를 쓰면 이틀 전 종가와 비교한 2거래일 등락률이 나온다.
    봉 날짜와 meta.regularMarketTime(거래소 시간대) 날짜를 비교해 직전 종가를 고른다.
    """
    if price is None:
        return 0.0
    prev = None
    rmt = meta.get("regularMarketTime")
    off = meta.get("gmtoffset") or 0
    if valid_bars and rmt is not None:
        try:
            rmt_date = datetime.fromtimestamp(rmt + off, tz=timezone.utc).date()
            last_date = datetime.fromtimestamp(valid_bars[-1][0] + off, tz=timezone.utc).date()
            if last_date < rmt_date:
                # 오늘 봉이 아직 없음 → 마지막 봉의 종가가 직전 거래일 종가
                prev = valid_bars[-1][1]
            elif len(valid_bars) >= 2:
                prev = valid_bars[-2][1]
        except Exception:
            prev = None
    if prev is None and len(valid_bars) >= 2:
        prev = valid_bars[-2][1]
    if prev:
        return round((float(price) - prev) / prev * 100.0, 2)
    # 일봉이 아예 없는 선물(ES=F 등) → 야후가 주는 당일 등락률
    pct = meta.get("regularMarketChangePercent")
    if pct is not None:
        return round(float(pct), 2)
    prev_c = meta.get("chartPreviousClose")
    if prev_c:
        return round((float(price) - float(prev_c)) / float(prev_c) * 100.0, 2)
    return 0.0


def fetch_yahoo(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=5d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    res = payload["chart"]["result"][0]
    meta = res["meta"]
    timestamps = res.get("timestamp") or []
    closes = res.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    valid = [(t, float(c)) for t, c in zip(timestamps, closes) if c is not None]
    price = meta.get("regularMarketPrice") or (valid[-1][1] if valid else None)
    prev_5d = meta.get("chartPreviousClose") or (valid[0][1] if valid else price)
    high_52w = meta.get("fiftyTwoWeekHigh")
    return {
        "symbol": symbol,
        "price": round(float(price), 2) if price is not None else None,
        "chg_1d": _yahoo_chg_1d(meta, valid, price),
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
    try:
        nurl = "https://m.stock.naver.com/api/news/list?category=mainnews&pageSize=8"
        nreq = urllib.request.Request(nurl, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(nreq, timeout=4) as r:
            items = json.loads(r.read().decode("utf-8"))
        for it in items:
            tit = (it.get("tit") or "").strip()
            oid = str(it.get("oid") or "").strip()
            aid = str(it.get("aid") or "").strip()
            ohnm = (it.get("ohnm") or "네이버증권").strip()
            dt_s = str(it.get("dt") or "")
            if not tit or not oid or not aid:
                continue
            ts, time_str = 0.0, ""
            if len(dt_s) >= 12:
                try:
                    dt_obj = datetime.strptime(dt_s[:14].ljust(14, "0"), "%Y%m%d%H%M%S").replace(tzinfo=KST)
                    ts, time_str = dt_obj.timestamp(), dt_obj.strftime("%m/%d %H:%M")
                except Exception:
                    pass
            out.append({
                "market": "KR",
                "title": tit,
                "source": f"네이버·{ohnm}",
                "link": f"https://n.news.naver.com/mnews/article/{oid}/{aid}",
                "time": time_str,
                "ts": ts,
            })
    except Exception:
        pass
    try:
        tg_channels = [
            ("주식 급등일보", "FastStockNews"),
            ("여의도스토리", "YeouidoStory2"),
            ("시황맨", "shmstory"),
            ("특징주 레이더", "characteristicstock"),
            ("번개맞은뉴스", "stock_messenger"),
        ]
        def _fetch_tg(ch):
            cname, slug = ch
            res_list = []
            try:
                turl = f"https://t.me/s/{slug}"
                treq = urllib.request.Request(turl, headers={"User-Agent": "Mozilla/5.0"})
                body = urllib.request.urlopen(treq, timeout=4).read().decode("utf-8", errors="ignore")
                blocks = body.split('class="tgme_widget_message_wrap')
                for blk in blocks[-6:]:
                    m_post = re.search(r'data-post="([^"]+)"', blk)
                    m_dt = re.search(r'datetime="([^"]+)"', blk)
                    m_txt = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
                    if not m_txt:
                        continue
                    raw = re.sub(r'<br\s*/?>', ' ', m_txt.group(1))
                    txt = html_lib.unescape(re.sub(r'<[^>]+>', ' ', raw))
                    txt = re.sub(r'https?://\S+', '', txt)
                    txt = re.sub(r'\s+', ' ', txt).strip()
                    if len(txt) < 12 or any(k in txt for k in ("아카데미", "마스터클래스", "아직도 안쓰고", "스폰서", "광고")):
                        continue
                    title_short = txt[:90] + ("…" if len(txt) > 90 else "")
                    ts, time_str = 0.0, ""
                    if m_dt:
                        try:
                            dt_obj = datetime.fromisoformat(m_dt.group(1).replace("Z", "+00:00")).astimezone(KST)
                            ts, time_str = dt_obj.timestamp(), dt_obj.strftime("%m/%d %H:%M")
                        except Exception:
                            pass
                    post_link = f"https://t.me/{m_post.group(1)}" if m_post else turl
                    res_list.append({
                        "market": "KR",
                        "title": title_short,
                        "source": f"텔레그램·{cname}",
                        "link": post_link,
                        "time": time_str,
                        "ts": ts,
                    })
            except Exception:
                pass
            return res_list[-2:]
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
            for ch_items in ex.map(_fetch_tg, tg_channels):
                out.extend(ch_items)
    except Exception:
        pass
    try:
        st_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saveticker-news.json")
        if os.path.isfile(st_path):
            with open(st_path, encoding="utf-8") as sf:
                out.extend(json.load(sf))
    except Exception:
        pass
    try:
        if os.path.isfile(OUT_PATH):
            with open(OUT_PATH, encoding="utf-8") as df:
                prev_news = json.load(df).get("news", [])
                out.extend(prev_news)
    except Exception:
        pass
    cutoff_ts = time.time() - 7 * 86400
    seen_titles = set()
    deduped = []
    out.sort(key=lambda x: x.get("ts", 0), reverse=True)
    for item in out:
        t = (item.get("title") or "").strip()
        if not t or t in seen_titles:
            continue
        if (item.get("ts") or 0) < cutoff_ts:
            continue
        seen_titles.add(t)
        deduped.append(item)

    def _has_ko(s):
        return bool(re.search(r"[가-힣]", s or ""))

    def _tr(text):
        for attempt in range(3):
            try:
                url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ko&dt=t&q={urllib.parse.quote(text)}"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    res = json.loads(r.read().decode("utf-8"))
                ko = "".join(seg[0] for seg in res[0] if seg and seg[0]).strip()
                if ko and _has_ko(ko):
                    return ko
            except Exception:
                time.sleep(0.3 * (attempt + 1))
        return text

    need_tr = [x for x in deduped if not _has_ko(x.get("title", ""))]
    if need_tr:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            translated = list(ex.map(lambda x: _tr(x["title"]), need_tr))
        for item, ko in zip(need_tr, translated):
            if ko and _has_ko(ko):
                if not item.get("title_en"):
                    item["title_en"] = item["title"]
                item["title"] = ko

    final_seen = set()
    final_list = []
    for item in deduped:
        t = (item.get("title") or "").strip()
        if not t or t in final_seen:
            continue
        final_seen.add(t)
        final_list.append(item)
    return final_list[:2000]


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


def _radar_num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


def _radar_json(url, timeout=5):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_radar_indices(quotes=None):
    out = []
    for code, name in [("KOSPI", "코스피"), ("KOSDAQ", "코스닥"), ("KPI200", "코스피200")]:
        px = pct = None
        try:
            d = _radar_json(f"https://polling.finance.naver.com/api/realtime/domestic/index/{code}", timeout=4)["datas"][0]
            px = _radar_num(d.get("closePrice"))
            pct = _radar_num(d.get("fluctuationsRatio"))
        except Exception:
            pass
        if px is None:
            try:
                d = _radar_json(f"https://m.stock.naver.com/api/index/{code}/basic", timeout=4)
                px = _radar_num(d.get("closePrice"))
                pct = _radar_num(d.get("fluctuationsRatio"))
            except Exception:
                pass
        if px is not None:
            out.append({"key": code, "name": name, "price": round(px, 2), "chg_1d": round(pct or 0.0, 2)})
    nq = None
    try:
        res = _radar_json("https://query1.finance.yahoo.com/v8/finance/chart/NQ=F?range=1d&interval=5m", timeout=5)["chart"]["result"][0]
        meta = res["meta"]
        px = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        if px is None:
            closes = [c for c in res.get("indicators", {}).get("quote", [{}])[0].get("close", []) if c is not None]
            px = closes[-1] if closes else None
        if px is not None:
            nq = {"key": "NQ=F", "name": "나스닥 선물", "price": round(float(px), 2),
                  "chg_1d": round((float(px) - float(prev)) / float(prev) * 100, 2) if prev else 0.0}
    except Exception:
        pass
    if nq is None and quotes and quotes.get("NQ=F") and quotes["NQ=F"].get("price") is not None:
        q = quotes["NQ=F"]
        nq = {"key": "NQ=F", "name": "나스닥 선물", "price": q["price"], "chg_1d": q.get("chg_1d", 0.0)}
    if nq:
        out.append(nq)
    return out


def fetch_top_themes(n=8):
    try:
        groups = _radar_json("https://m.stock.naver.com/api/stocks/theme?page=1&pageSize=100", timeout=6).get("groups") or []
    except Exception:
        return []
    groups = sorted(groups, key=lambda g: _radar_num(g.get("changeRate")) or 0.0, reverse=True)[:n]

    def _detail(g):
        stocks = []
        try:
            dd = _radar_json(f"https://m.stock.naver.com/api/stocks/theme/{g.get('no')}?page=1&pageSize=50", timeout=5)
            for s in dd.get("stocks") or []:
                if s.get("stockEndType") not in (None, "stock"):
                    continue
                px = _radar_num(s.get("closePrice"))
                pct = _radar_num(s.get("fluctuationsRatio"))
                if px is None or pct is None:
                    continue
                stocks.append({"code": s.get("itemCode"), "name": s.get("stockName"), "price": round(px), "chg_1d": round(pct, 2)})
        except Exception:
            pass
        stocks.sort(key=lambda x: x["chg_1d"], reverse=True)
        return stocks[:3]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        details = list(ex.map(_detail, groups))
    out = []
    for i, (g, stocks) in enumerate(zip(groups, details)):
        out.append({
            "rank": i + 1, "no": g.get("no"), "name": g.get("name"),
            "avg": round(_radar_num(g.get("changeRate")) or 0.0, 2),
            "rise": int(g.get("riseCount") or 0), "fall": int(g.get("fallCount") or 0),
            "steady": int(g.get("steadyCount") or 0), "total": int(g.get("totalCount") or 0),
            "stocks": stocks,
        })
    return out


def fetch_high52(top_themes, limit=8):
    items, seen = [], set()
    for mkt in ("KOSPI", "KOSDAQ"):
        for start in (0, 100):
            try:
                d = _radar_json(f"https://m.stock.naver.com/api/stocks/high52week/{mkt}?startIdx={start}&pageSize=100", timeout=6)
            except Exception:
                break
            rows = d.get("stocks") or []
            for s in rows:
                if s.get("stockEndType") != "stock":
                    continue
                code = str(s.get("itemCode") or "")
                name = str(s.get("stockName") or "").strip()
                if not code or not name or code in seen or "클래스" in name:
                    continue
                px = _radar_num(s.get("closePrice"))
                pct = _radar_num(s.get("fluctuationsRatio"))
                vol = _radar_num(s.get("accumulatedTradingVolumeRaw")) or _radar_num(s.get("accumulatedTradingVolume")) or 0
                if px is None or pct is None or vol <= 0:
                    continue
                seen.add(code)
                items.append({
                    "code": code, "name": name, "price": round(px), "chg_1d": round(pct, 2),
                    "market": mkt, "tv": _radar_num(s.get("accumulatedTradingValueRaw")) or 0.0,
                })
            if len(rows) < 100:
                break
    theme_of = {}
    for t in top_themes:
        for st in t.get("stocks") or []:
            theme_of.setdefault(st["code"], t["name"])
    items.sort(key=lambda x: x["tv"], reverse=True)
    out = []
    for it in items[:limit]:
        tag = "신규상장" if re.search(r"[A-Za-z]", it["code"]) else theme_of.get(it["code"], "")
        out.append({"code": it["code"], "name": it["name"], "tag": tag, "price": it["price"],
                    "chg_1d": it["chg_1d"], "market": it["market"]})
    return out


def fetch_market_alerts(quotes=None):
    """📡 증시 레이더 — 시장경보 종목(투자경고·투자위험·단기과열).
    KRX 목록은 하루 단위 캐시(build_market_alerts.py), 현재가·상태는 이번 quotes 기준으로 재계산."""
    try:
        import build_market_alerts
        return build_market_alerts.build(quotes=quotes, themes=THEMES)
    except Exception as e:  # noqa: BLE001
        print("market_alerts build failed:", e)
        try:
            with open(OUT_PATH, "r", encoding="utf-8") as f:
                return (json.load(f).get("radar") or {}).get("market_alerts") or {}
        except Exception:
            return {}


def fetch_radar(quotes=None):
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_themes = ex.submit(fetch_top_themes, 8)
        f_idx = ex.submit(fetch_radar_indices, quotes)
        themes = f_themes.result()
        indices = f_idx.result()
    high52 = fetch_high52(themes, 8)
    market_alerts = fetch_market_alerts(quotes)
    wd = ["월", "화", "수", "목", "금", "토", "일"][datetime.now(KST).weekday()]
    return {
        "indices": indices,
        "high52": high52,
        "top_themes": themes,
        "market_alerts": market_alerts,
        "time": datetime.now(KST).strftime("%m.%d") + f"({wd}) " + datetime.now(KST).strftime("%H:%M"),
    }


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


def fetch_najuda():
    import re
    sentiment = {}
    cal_extra = []
    try:
        req = urllib.request.Request("https://najudastocknote.com/", headers={"User-Agent": "Mozilla/5.0", "Referer": "https://najudastocknote.com/"})
        html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")
        m = re.search(r"const DATA\s*=\s*(\{.*?\});", html)
        if m:
            d = json.loads(m.group(1))
            fg = d.get("FG") or {}
            fg_dates = fg.get("dates") or []
            fg_scores = fg.get("score") or []
            comps = []
            for c in (fg.get("comp") or []):
                vs = c.get("v") or []
                if vs:
                    comps.append({"name": c.get("name"), "desc": c.get("desc"), "score": round(float(vs[-1]), 1)})
            if fg_scores:
                dt_s = str(fg_dates[-1]) if fg_dates else ""
                fmt_d = f"{dt_s[:4]}-{dt_s[4:6]}-{dt_s[6:8]}" if len(dt_s) == 8 else dt_s
                sentiment["kr_fg"] = {"date": fmt_d, "score": round(float(fg_scores[-1]), 1), "components": comps}
            cnn = d.get("CNN") or {}
            if cnn.get("now") is not None:
                sentiment["us_fg"] = {"score": cnn.get("now"), "updated": cnn.get("upd") or "", "hist": cnn.get("hist") or []}
            adr = d.get("ADR") or {}
            a_dates = adr.get("dates") or []
            if adr.get("k") and adr.get("q"):
                dt_s = str(a_dates[-1]) if a_dates else ""
                fmt_d = f"{dt_s[:4]}-{dt_s[4:6]}-{dt_s[6:8]}" if len(dt_s) == 8 else dt_s
                sentiment["adr"] = {
                    "date": fmt_d,
                    "kospi": round(float(adr["k"][-1]), 2),
                    "kosdaq": round(float(adr["q"][-1]), 2),
                    "ku": (adr.get("ku") or [0])[-1],
                    "kd": (adr.get("kd") or [0])[-1],
                    "qu": (adr.get("qu") or [0])[-1],
                    "qd": (adr.get("qd") or [0])[-1],
                }
            # Months events (2026-12, 2027-01)
            months = d.get("months") or {}
            for ym in ["2026-12", "2027-01"]:
                m_obj = months.get(ym) or {}
                for day_lbl, items in (m_obj.get("D") or []):
                    m_day = re.match(r"(\d+)", str(day_lbl))
                    if not m_day:
                        continue
                    ymd = f"{ym}-{int(m_day.group(1)):02d}"
                    if ymd < "2026-12-26":
                        continue
                    sorted_items = sorted(items, key=lambda x: (0 if (len(x) > 1 and x[1]) else 1))
                    added = 0
                    for it in sorted_items:
                        title = (it[0] or "").strip()
                        if not title:
                            continue
                        is_us = title.startswith(("美)", "日)", "유로존)", "中)", "대만)"))
                        hi = bool(len(it) > 1 and it[1])
                        if not hi and any(k in title for k in ("추가상장", "스팩", "조회공시", "거래정지", "변경상장")):
                            continue
                        cal_extra.append({
                            "date": ymd,
                            "market": "US" if is_us else "KR",
                            "title": title[:70],
                            "tag": "주요" if hi else "나주다",
                        })
                        added += 1
                        if added >= 3:
                            break
            # Lockup release (보호예수 해제)
            lock = d.get("LOCK") or {}
            for ymd, rows in lock.items():
                if ymd < "2026-12-26" or not str(ymd).startswith(("2026-12", "2027-01")):
                    continue
                for r in rows[:2]:
                    name = r[0] if len(r) > 0 else ""
                    term = r[1] if len(r) > 1 else ""
                    qty = r[2] if len(r) > 2 else ""
                    if name:
                        cal_extra.append({
                            "date": ymd,
                            "market": "KR",
                            "title": f"🔒 [보호예수] {name} ({term} · {qty}주)",
                            "tag": "보호예수",
                        })
            cal_extra = cal_extra[:80]
    except Exception:
        pass
    return sentiment, cal_extra


def main():
    all_symbols = [x["symbol"] for x in INDICES if not x["symbol"].startswith("KOSPI_")]
    for t in THEMES:
        all_symbols.extend(s["symbol"] for s in t["stocks"])
        all_symbols.extend(t["etfs"])
    all_symbols = list(dict.fromkeys(all_symbols))

    quotes = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(fetch_yahoo, sym): sym for sym in all_symbols}
        for fut in concurrent.futures.as_completed(futs):
            sym = futs[fut]
            try:
                quotes[sym] = fut.result()
            except Exception:
                quotes[sym] = {"symbol": sym, "price": None, "chg_1d": 0.0, "chg_5d": 0.0, "dd_52w": None}
    quotes.update(fetch_krx_futures())
    radar = fetch_radar(quotes)

    sentiment, najuda_cal = fetch_najuda()
    cafe_digest = {}
    try:
        cd_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "najuda-cafe-digest.json")
        if os.path.exists(cd_path):
            with open(cd_path, "r", encoding="utf-8") as f:
                cafe_digest = json.load(f)
    except Exception:
        pass
    kr_3gang = []
    try:
        k_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kr-3gang.json")
        if os.path.exists(k_path):
            with open(k_path, "r", encoding="utf-8") as f:
                kr_3gang = json.load(f)
            # Live-sync cur, chg, dist_g1, and status from fetched quotes (158/158 KR stocks)
            kr_price_map = {}
            for sym, q in quotes.items():
                if sym.endswith(".KS") or sym.endswith(".KQ"):
                    code = sym.split(".")[0].zfill(6)
                    if q.get("price") is not None:
                        kr_price_map[code] = (q["price"], q.get("chg_1d"))
            updated_cnt = 0
            for row in kr_3gang:
                code = str(row.get("code", "")).zfill(6)
                hit = kr_price_map.get(code)
                if not hit or not hit[0]:
                    continue
                cur_val = int(round(float(hit[0])))
                row["cur"] = cur_val
                if hit[1] is not None:
                    row["chg"] = round(float(hit[1]), 2)
                g1 = row.get("g1")
                p1 = row.get("p1")
                g2 = row.get("g2")
                p2 = row.get("p2")
                if g1:
                    row["dist_g1"] = round((cur_val - g1) / g1 * 100, 1)
                if g2 and cur_val <= g2:
                    row["status"] = "2번 가유포 도달"
                elif p2 and cur_val <= p2:
                    row["status"] = "2번 전저점 터치·이탈"
                elif g1 and cur_val <= g1:
                    row["status"] = "1번 가유포 도달"
                elif p1 and cur_val <= p1:
                    row["status"] = "1번 전저점 터치·이탈"
                else:
                    row["status"] = "대기"
                updated_cnt += 1
            if updated_cnt > 0:
                with open(k_path, "w", encoding="utf-8") as f:
                    json.dump(kr_3gang, f, ensure_ascii=False, indent=2)
                print(f"Synced kr-3gang.json live prices: {updated_cnt}/{len(kr_3gang)}")
    except Exception as e:
        print("kr-3gang sync error:", e)
    payload = {
        "indices": [{**i, **quotes.get(i["symbol"], {})} for i in INDICES],
        "themes": sorted([
            {
                "id": t["id"], "market": t["market"], "emoji": t["emoji"], "name": t["name"], "desc": t["desc"],
                "etfs": [{"symbol": e, **quotes.get(e, {})} for e in t["etfs"]],
                "stocks": [{**s, **quotes.get(s["symbol"], {}), "market": t["market"]} for s in t["stocks"]],
            }
            for t in THEMES
        ], key=lambda x: 0 if x["market"] == "KR" else 1),
        "news": fetch_news(),
        "cafe_digest": cafe_digest,
        "kr_3gang": kr_3gang,
        "charts": fetch_charts(),
        "radar": radar,
        "closingReports": load_closing_reports(),
        "briefings": load_briefings(),
        "sentiment": sentiment,
        "najuda_cal": najuda_cal,
        "updated": time.strftime("%m/%d %H:%M", time.localtime()),
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("Updated", OUT_PATH, "at", payload["updated"])
    # 💼 영웅문(키움) 관심종목 탭은 2026-12-30 제거 — build_kiwoom_watchlist 자동 호출도 중단(파일은 보존).
    # 🇺🇸 미증시 레이더(us-radar.json)도 함께 갱신
    try:
        import build_us_radar
        build_us_radar.main()
    except Exception as e:  # noqa: BLE001
        print("us-radar build failed:", e)


if __name__ == "__main__":
    main()
