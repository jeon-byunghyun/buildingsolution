#!/usr/bin/env python3
"""
경제·시장지표 수집 -> indicators.js / indicators.json (economy.html 이 읽는 파일)

사용법 (Windows 명령 프롬프트)
  python fetch_indicators.py                      # 미국/글로벌 지표(FRED, 키 불필요)만 수집
  set ECOS_KEY=발급받은_ECOS_인증키
  python fetch_indicators.py                      # 한국은행 ECOS 지표까지 수집
  python fetch_indicators.py --start 2010-01-01   # 시작일 지정

ECOS 코드 확인/탐색 도구 (ECOS_KEY 필요)
  python fetch_indicators.py --find 건설          # 통계표 이름에 '건설'이 들어간 표 찾기
  python fetch_indicators.py --discover 101Y003   # 해당 통계표의 항목 코드/기간/단위 보기

지표 추가/수정은 아래 SERIES 목록만 고치면 됩니다.
  source='fred'  : code=FRED 시리즈 ID (키 불필요, fredgraph.csv 사용)
  source='ecos'  : code=통계표코드, cycle=D/M/Q/A, items=[항목코드, ...]
  verified=False : 코드를 제가 확정하지 못한 항목. 실패하면 --discover 로 항목 코드를 확인해 고치세요.
"""
import argparse
import csv
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

G_RATE = "금리·통화"
G_FX = "환율·달러"
G_EQ = "주식·변동성"
G_MACRO = "물가·실물"
G_CONS = "건설·주택"

SERIES = [
    # ---- 금리·통화
    dict(id="kr_base_rate", name="한국 기준금리", group=G_RATE, unit="%", source="ecos", code="722Y001", cycle="D", items=["0101000"], verified=True),
    dict(id="us_fedfunds", name="미국 기준금리(연방기금금리)", group=G_RATE, unit="%", source="fred", code="FEDFUNDS", freq="M", verified=True),
    dict(id="us_10y", name="미국 국채 10년", group=G_RATE, unit="%", source="fred", code="DGS10", freq="D", verified=True),
    dict(id="us_2y", name="미국 국채 2년", group=G_RATE, unit="%", source="fred", code="DGS2", freq="D", verified=True),
    dict(id="us_10y2y", name="미국 장단기 금리차(10Y-2Y)", group=G_RATE, unit="%p", source="fred", code="T10Y2Y", freq="D", verified=True),
    dict(id="us_mortgage30", name="미국 30년 모기지 금리", group=G_RATE, unit="%", source="fred", code="MORTGAGE30US", freq="W", verified=True),
    dict(id="us_m2", name="미국 M2 통화량", group=G_RATE, unit="십억 달러", source="fred", code="M2SL", freq="M", yoy=True, verified=True),
    dict(id="kr_m2", name="한국 M2 통화량(광의통화)", group=G_RATE, unit="십억 원", source="ecos", code="101Y003", cycle="M", items=["BBHS00"], yoy=True, verified=False),
    dict(id="kr_gov3y", name="한국 국고채 3년", group=G_RATE, unit="%", source="ecos", code="817Y002", cycle="D", items=["010200000"], verified=False),
    # ---- 환율·달러
    dict(id="usdkrw", name="원/달러 환율", group=G_FX, unit="원", source="fred", code="DEXKOUS", freq="D", verified=True),
    dict(id="usd_index", name="달러지수(광의 무역가중)", group=G_FX, unit="지수", source="fred", code="DTWEXBGS", freq="D", verified=True),
    # ---- 주식·변동성
    dict(id="sp500", name="S&P 500", group=G_EQ, unit="지수", source="fred", code="SP500", freq="D", verified=True),
    dict(id="nasdaq", name="나스닥 종합", group=G_EQ, unit="지수", source="fred", code="NASDAQCOM", freq="D", verified=True),
    dict(id="vix", name="VIX(변동성지수)", group=G_EQ, unit="지수", source="fred", code="VIXCLS", freq="D", verified=True),
    dict(id="kospi", name="KOSPI", group=G_EQ, unit="지수", source="ecos", code="802Y001", cycle="D", items=["0001000"], verified=False),
    # ---- 물가·실물
    dict(id="kr_cpi", name="한국 소비자물가지수(총지수)", group=G_MACRO, unit="지수", source="ecos", code="901Y009", cycle="M", items=["0"], yoy=True, verified=True),
    dict(id="us_cpi", name="미국 소비자물가지수(CPI)", group=G_MACRO, unit="지수", source="fred", code="CPIAUCSL", freq="M", yoy=True, verified=True),
    dict(id="us_unrate", name="미국 실업률", group=G_MACRO, unit="%", source="fred", code="UNRATE", freq="M", verified=True),
    dict(id="wti", name="WTI 유가", group=G_MACRO, unit="달러/배럴", source="fred", code="DCOILWTICO", freq="D", verified=True),
    # ---- 건설·주택 (미국. 한국 건설지표는 KOSIS/국토부 통계 추가 예정)
    dict(id="us_housing_starts", name="미국 주택착공", group=G_CONS, unit="천 호(연율)", source="fred", code="HOUST", freq="M", verified=True),
    dict(id="us_permits", name="미국 건축허가", group=G_CONS, unit="천 호(연율)", source="fred", code="PERMIT", freq="M", verified=True),
    dict(id="us_case_shiller", name="미국 주택가격지수(Case-Shiller)", group=G_CONS, unit="지수", source="fred", code="CSUSHPINSA", freq="M", yoy=True, verified=True),
]

UA = {"User-Agent": "Mozilla/5.0 (economy-indicators)"}


def http_get(url, timeout=40, retries=3):
    last = None
    for a in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(e)
        time.sleep(1 + a)
    raise RuntimeError(last or "요청 실패")


def to_iso(t, cycle):
    t = str(t)
    if cycle == "D":
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}"
    if cycle == "M":
        return f"{t[:4]}-{t[4:6]}-01"
    if cycle == "Q":  # 예: 2026Q1 또는 20261
        q = int(t[-1])
        return f"{t[:4]}-{(q - 1) * 3 + 1:02d}-01"
    return f"{t[:4]}-01-01"


def fetch_fred(code, start):
    txt = http_get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={urllib.parse.quote(code)}&cosd={start}")
    rows = list(csv.reader(io.StringIO(txt)))
    out = []
    for r in rows[1:]:
        if len(r) < 2 or r[1].strip() in ("", "."):
            continue
        try:
            out.append((r[0].strip(), float(r[1])))
        except ValueError:
            continue
    if not out:
        raise RuntimeError("데이터 없음(시리즈 ID 확인)")
    return out


def ecos_url(service, key, *parts):
    return f"https://ecos.bok.or.kr/api/{service}/{key}/json/kr/" + "/".join(str(p) for p in parts)


def ecos_rows(txt, service):
    j = json.loads(txt)
    if service in j:
        return j[service].get("row", [])
    res = j.get("RESULT", {})
    raise RuntimeError(f"ECOS 응답: {res.get('CODE', '?')} {res.get('MESSAGE', '')}".strip())


def fetch_ecos(code, cycle, items, start, key):
    s = start.replace("-", "")
    today = date.today()
    e = {"D": today.strftime("%Y%m%d"), "M": today.strftime("%Y%m"), "Q": f"{today.year}Q{(today.month - 1) // 3 + 1}",
         "A": str(today.year)}[cycle]
    s = {"D": s[:8], "M": s[:6], "Q": f"{s[:4]}Q1", "A": s[:4]}[cycle]
    url = ecos_url("StatisticSearch", key, 1, 100000, code, cycle, s, e, *items)
    rows = ecos_rows(http_get(url), "StatisticSearch")
    out = []
    for r in rows:
        v = str(r.get("DATA_VALUE", "")).replace(",", "").strip()
        if v in ("", "-"):
            continue
        try:
            out.append((to_iso(r["TIME"], cycle), float(v)))
        except (ValueError, KeyError):
            continue
    if not out:
        raise RuntimeError("데이터 없음(통계표/항목 코드 확인)")
    return out


def thin_daily(points):
    """일간 데이터는 주 단위(주의 마지막 값)로 줄이고, 마지막 관측치는 항상 유지."""
    seen = {}
    for d, v in points:
        y, w, _ = date.fromisoformat(d).isocalendar()
        seen[(y, w)] = (d, v)
    out = sorted(seen.values())
    if out[-1] != points[-1]:
        out.append(points[-1])
    return out


def yoy_series(points):
    m = {d[:7]: v for d, v in points}
    out = []
    for d, v in points:
        y, mo = int(d[:4]), d[5:7]
        base = m.get(f"{y - 1}-{mo}")
        if base:
            out.append((d, round((v / base - 1) * 100, 3)))
    return out


def build(series_list, start, ecos_key, log):
    result, failed = [], []
    for s in series_list:
        try:
            if s["source"] == "fred":
                pts = fetch_fred(s["code"], start)
            else:
                if not ecos_key:
                    log(f"  건너뜀(ECOS_KEY 없음): {s['name']}")
                    continue
                pts = fetch_ecos(s["code"], s["cycle"], s["items"], start, ecos_key)
            freq = s.get("freq") or s.get("cycle")
            if freq == "D":
                pts = thin_daily(pts)
            base = dict(id=s["id"], name=s["name"], group=s["group"], unit=s["unit"], freq=freq,
                        source="FRED" if s["source"] == "fred" else "한국은행 ECOS")
            result.append({**base, "data": [[d, round(v, 4)] for d, v in pts]})
            log(f"  OK  {s['name']}  ({len(pts):,}점, 최근 {pts[-1][0]})")
            if s.get("yoy") and freq == "M":
                y = yoy_series(pts)
                if y:
                    result.append({**base, "id": s["id"] + "_yoy", "name": s["name"] + " 전년동월비", "unit": "%",
                                   "data": [[d, v] for d, v in y]})
        except Exception as e:  # 한 지표가 실패해도 나머지는 계속
            tag = "" if s.get("verified", True) else "  [코드 미확정: --discover 로 확인]"
            failed.append((s["name"], str(e) + tag))
            log(f"  실패 {s['name']}: {e}{tag}")
    return result, failed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--find", help="ECOS 통계표 이름 검색")
    ap.add_argument("--discover", help="ECOS 통계표코드의 항목 목록")
    a = ap.parse_args()
    key = os.environ.get("ECOS_KEY", "").strip()

    if a.find or a.discover:
        if not key:
            sys.exit("ECOS_KEY 환경변수가 필요합니다. 예) set ECOS_KEY=발급받은키")
        if a.find:
            rows = ecos_rows(http_get(ecos_url("StatisticTableList", key, 1, 10000)), "StatisticTableList")
            hit = [r for r in rows if a.find in r.get("STAT_NAME", "")]
            for r in hit:
                print(r.get("STAT_CODE"), r.get("STAT_NAME"), r.get("CYCLE", ""))
            print(f"\n{len(hit)}개 (키워드: {a.find})")
        else:
            rows = ecos_rows(http_get(ecos_url("StatisticItemList", key, 1, 500, a.discover)), "StatisticItemList")
            for r in rows:
                print(r.get("ITEM_CODE"), "|", r.get("ITEM_NAME"), "|", r.get("CYCLE"), r.get("START_TIME"), "~",
                      r.get("END_TIME"), "|", r.get("UNIT_NAME", ""))
        return

    print(f"수집 시작 (시작일 {a.start}, ECOS {'사용' if key else '미사용'})")
    result, failed = build(SERIES, a.start, key, print)
    payload = dict(generated=datetime.now().strftime("%Y-%m-%d %H:%M"), sample=False, series=result)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (out / "indicators.json").write_text(text, encoding="utf-8")
    (out / "indicators.js").write_text("window.INDICATORS=" + text + ";", encoding="utf-8")
    print(f"\n완료: {len(result)}개 시계열 -> {out / 'indicators.js'}")
    if failed:
        print(f"실패 {len(failed)}개:")
        for n, why in failed:
            print(f"  - {n}: {why}")


if __name__ == "__main__":
    main()
