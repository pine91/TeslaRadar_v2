"""Point-in-time earnings research, causal caveats, and forecast assumptions."""
import asyncio
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas_market_calendars as calendars
import yfinance as yf

from radar.evidence import timestamp, valid_url
from radar.sources import ET

INPUTS = Path(__file__).with_name("research_inputs.json")
BENCHMARKS = {"TSLA": "Tesla", "^GSPC": "S&P 500", "^IXIC": "Nasdaq", "CARZ": "CARZ 자동차·모빌리티 ETF"}
NAMES = {"revenue_musd": "매출 (백만 달러)", "eps_gaap_diluted": "GAAP 희석 EPS (달러)", "deliveries": "차량 인도량 (대)"}


def surprises(period, actuals):
    result = {}
    for row in period.get("consensus", []):
        name = row["metric"]
        release = period.get("delivery" if name == "deliveries" else "earnings", {})
        published = row["date"]
        release_date = release.get("date")
        expected, actual = row["value"], actuals.get(name)
        if not (release_date and date.fromisoformat(published) < date.fromisoformat(release_date)
                and valid_url(row["url"]) and actual is not None):
            continue
        if name not in result or result[name]["date"] < published:
            result[name] = {**row, "actual": actual, "delta": round(actual - expected, 6),
                            "pct": round((actual - expected) / expected * 100, 4) if expected > 0 else None}
    return result


def scenarios(baseline, assumptions):
    if not baseline:
        return {}
    table = {}
    for name, change in assumptions["scenarios"].items():
        auto = baseline["auto_revenue"] * (1 + change["units"]) * (1 + change["auto_revenue_per_delivery"])
        energy = baseline["energy_revenue"] * (1 + change["energy"])
        services = baseline["services_revenue"] * (1 + change["services"])
        revenue = auto + energy + services
        margin = baseline["operating_margin"] + change["margin_pp"] / 100
        ocf = baseline["operating_cash_flow"] * (1 + change["operating_cash_flow"])
        capex = baseline["capex"] * (1 + change["capex"])
        table[name] = {"auto": round(auto, 2), "energy": round(energy, 2), "services": round(services, 2),
                       "revenue": round(revenue, 2), "operating_income": round(revenue * margin, 2),
                       "operating_cash_flow": round(ocf, 2), "capex": round(capex, 2), "fcf": round(ocf - capex, 2)}
    return table


def event_window(published, schedule, now):
    """Compare last close before event to the close of the first affected session."""
    earlier = schedule[schedule["market_close"] < published]
    impacted = schedule[schedule["market_close"] >= published]
    if earlier.empty or impacted.empty:
        return {}
    session = impacted.iloc[0]
    start_day = earlier.index[-1].date()
    end_day = impacted.index[0].date()
    local = published.astimezone(ET)
    if local >= session["market_open"]:
        timing = "intraday"
    elif local.date() == start_day:
        timing = "after_close"
    elif local.date() == end_day:
        timing = "before_open"
    else:
        timing = "non_trading_day"
    return {"before": start_day.isoformat(), "after": end_day.isoformat(),
            "timing": timing, "complete": session["market_close"] <= now}


def market_reaction(event, now):
    published = timestamp(event.get("accepted_at"))
    if not published:
        return {}
    day = published.astimezone(ET).date()
    schedule = calendars.get_calendar("NASDAQ").schedule(day - timedelta(days=10), day + timedelta(days=10))
    window = event_window(published, schedule, now)
    if not window.get("complete"):
        return window
    end = date.fromisoformat(window["after"]) + timedelta(days=1)
    window["returns"] = {}
    for symbol in BENCHMARKS:
        try:
            data = yf.Ticker(symbol).history(start=window["before"], end=end.isoformat(),
                                            auto_adjust=False, raise_errors=True, timeout=8)
            bars = {stamp.date().isoformat(): float(row.Close) for stamp, row in data.iterrows()}
            first, last = bars[window["before"]], bars[window["after"]]
            if 0 < first < float("inf") and 0 < last < float("inf"):
                window["returns"][symbol] = round((last / first - 1) * 100, 4)
        except Exception:
            continue
    return window


def read_previous(directory, date_kst):
    paths = sorted((p for p in directory.glob("????-??-??.research.json") if p.name[:10] < date_kst), reverse=True)
    for path in paths:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("scenario_results"):
                return record
        except (OSError, ValueError):
            continue
    return {}


async def research_snapshot(state, directory, date_kst):
    inputs = json.loads(INPUTS.read_text(encoding="utf-8-sig"))
    snapshot = state.get("financials", {})
    latest = snapshot.get("latest") or {}
    period_end = latest.get("period_end")
    period = inputs["periods"].get(period_end, {})
    releases = snapshot.get("earnings_events", [])
    earnings = period.get("earnings", {})
    confirmed = next((item for item in releases if item["accession"] == earnings.get("accession")), {})
    event = confirmed or latest
    reaction = await asyncio.to_thread(market_reaction, event, datetime.now(timezone.utc)) if event else {}
    window = state.get("news", {})
    release_cutoff = timestamp(window.get("end")) or datetime.now(timezone.utc)
    policy_candidates = [
        row for row in window.get("documents", [])
        if row.get("official") and valid_url(row["url"]) and timestamp(row.get("published"))
        and timestamp(row["published"]) <= release_cutoff
        and re.search(r"\b(?:tariffs?|federal funds|interest rates?|monetary policy decisions?|policy rates?)\b", row["title"], re.I)
    ]
    policy_reaction = {}
    if policy_candidates:
        official = max(policy_candidates, key=lambda row: timestamp(row["published"]))
        policy_reaction = {"source": official, "reaction": await asyncio.to_thread(
            market_reaction, {"accepted_at": official["published"]}, release_cutoff)}
    baseline = period.get("baseline", {})
    actuals = {"revenue_musd": snapshot.get("metrics", {}).get("revenue", {}).get("current"),
               "eps_gaap_diluted": snapshot.get("metrics", {}).get("eps_gaap_diluted", {}).get("current", baseline.get("eps_gaap_diluted")), "deliveries": period.get("delivery", {}).get("actual")}
    if actuals["revenue_musd"] is not None and (latest.get("form") or "").startswith("10-Q"):
        actuals["revenue_musd"] /= 1_000_000
    else:
        actuals["revenue_musd"] = None
    previous = read_previous(directory, date_kst)
    return {"as_of": date_kst, "period_end": period_end, "filing": latest, "event": event, "earnings": earnings,
            "reaction": reaction, "policy_reaction": policy_reaction, "sources": period, "policy_documents": [
                row for row in window.get("documents", [])
                if row.get("official") and row.get("category") == "미국 정부" and valid_url(row["url"])
            ][:4],
            "surprises": surprises(period, actuals), "assumptions": inputs["assumptions"],
            "scenario_results": scenarios(baseline, inputs["assumptions"]),
            "previous": {key: previous.get(key) for key in ("as_of", "period_end", "assumptions", "scenario_results")}}


def research_report(item):
    if not item:
        return ""
    period = item["period_end"] or "미확인"
    prior = item["previous"]
    event = item["event"]
    lines = ["## 투자 가설 업데이트", "", f'- **확인한 회계기간** {period}']
    if prior["as_of"]:
        changed = prior["assumptions"] != item["assumptions"]
        lines.append(f'- **가정 변경** {prior["as_of"]} 대비 ' + ("시나리오 입력이 변경됐습니다." if changed else "같은 시나리오 입력을 적용했습니다."))
        if prior["period_end"] != item["period_end"]:
            lines.append(f'- **기준 변경** 회계기간이 {prior["period_end"]}에서 {period}로 바뀌었습니다.')
    else:
        lines.append("- **가정 변경** 이전 날짜의 비교 기록이 아직 없습니다.")
    lines += ["- **다음 확인** 인도량과 차량 단위당 매출, 에너지 매출, 영업현금흐름과 설비투자 변화.",
              "", "### 공시 전 기대 대비 실제", ""]
    if item["surprises"]:
        lines += ["Tesla IR이 공개한 애널리스트 평균을 사용합니다. 자료가 공개된 날짜가 해당 발표일보다 앞서는 경우만 비교합니다.", "",
                  "| 항목 | 예상 | 실제 | 차이 | 발표 전 예상 자료 |", "| --- | ---: | ---: | ---: | --- |"]
        for key, row in item["surprises"].items():
            precision = 2 if key == "eps_gaap_diluted" else 0
            lines.append(f'| {NAMES[key]} | {row["value"]:,.{precision}f} | {row["actual"]:,.{precision}f} | '
                         f'{row["delta"]:+,.{precision}f} | [{row["date"]}]({row["url"]}) |')
        if item["filing"]:
            lines.append(f'\n[실제 매출 및 GAAP EPS 공시]({item["filing"]["url"]})')
        delivery = item["sources"].get("delivery")
        if delivery:
            lines.append(f'[실제 차량 인도량 발표]({delivery["url"]})')
    else:
        lines.append("이 회계기간에서 발표 전에 공개된 비교 가능한 컨센서스를 확인하지 못했습니다.")
    lines += ["", "### 정책 원문과 실적 연결", ""]
    policy = item["sources"].get("policy")
    if policy:
        lines.append(f'Tesla는 해당 분기 에너지·자동차 매출원가를 각각 {policy["energy_cost_refund"]:,}·'
                     f'{policy["auto_cost_refund"]:,}백만 달러 낮추는 관세 환급을 인식했습니다. '
                     f'고객에 돌려줄 {policy["customer_refund"]:,}백만 달러는 에너지 매출에서 차감했습니다. '
                     f'[SEC 주석 · {policy["section"]}]({policy["url"]})')
        lines.append("다음 분기에는 같은 환급이 반복되는지 확인해 기초 마진과 일회성 영향을 구분합니다.")
    for document in item["policy_documents"]:
        title = " ".join(document["title"].split()).replace("[", "(").replace("]", ")").replace("<", "").replace(">", "")
        lines.append(f'- 연방관보 {document["published"]} · {document.get("policy_status", "유형 미확인")} · '
                     f'[{title}]({document["url"]}) · Tesla 직접 적용 여부 미확인')
    lines += ["", "### 사업별 시나리오", ""]
    if item["scenario_results"]:
        labels = {"down": "하방", "base": "공시 기준", "up": "상방"}
        lines += ["단위는 백만 달러입니다. 자동 가정은 민감도 예시입니다. 차량 단위당 매출은 자동차 전체 매출의 대용치이며 실제 판매가격과 범위가 다릅니다.",
                  "", "| 경우 | 인도량 | 단위당 매출 | 에너지 매출 | 서비스 매출 | 마진 | 영업현금흐름 | 설비투자 |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for name, a in item["assumptions"]["scenarios"].items():
            lines.append(f'| {labels[name]} | {a["units"]:+.0%} | {a["auto_revenue_per_delivery"]:+.0%} | '
                         f'{a["energy"]:+.0%} | {a["services"]:+.0%} | {a["margin_pp"]:+.0f}%p | '
                         f'{a["operating_cash_flow"]:+.0%} | {a["capex"]:+.0%} |')
        lines += ["", "| 경우 | 자동차 | 에너지 | 서비스 | 총매출 | 영업이익 | 설비투자 | 잉여현금흐름 |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for name, row in item["scenario_results"].items():
            lines.append(f"| {labels[name]} | " + " | ".join(f'{row[key]:,.0f}' for key in (
                "auto", "energy", "services", "revenue", "operating_income", "capex", "fcf")) + " |")
        if prior.get("scenario_results"):
            old = prior["scenario_results"].get("base", {})
            new = item["scenario_results"]["base"]
            if {"operating_income", "fcf"} <= old.keys():
                lines.append(f'\n이전 보고서 기준 대비 영업이익 {new["operating_income"] - old["operating_income"]:+,.0f}, '
                             f'잉여현금흐름 {new["fcf"] - old["fcf"]:+,.0f}백만 달러.')
        lines.append(f'\n[분기 기준 원문]({item["sources"]["baseline"]["url"]})')
    else:
        lines.append("사업별 분기 기준 자료가 확인될 때까지 계산을 보류합니다.")
    lines += ["", "### 실적 공시 전후 정규장 반응", ""]
    reaction = item["reaction"]
    if event.get("accepted_at"):
        accepted = timestamp(event["accepted_at"])
        lines.append(f'SEC {event["form"]} 접수 {accepted.astimezone(ET):%Y-%m-%d %H:%M:%S %Z}. '
                     f'[SEC 원문]({event["url"]})')
        if item["earnings"].get("url") and event.get("accession") == item["earnings"].get("accession"):
            lines.append(f'[테슬라 실적 발표]({item["earnings"]["url"]}) · 반응 계산 기준 시각은 SEC 접수 시각입니다.')
    if reaction.get("returns"):
        labels = {"after_close": "장 마감 후", "before_open": "장 시작 전", "intraday": "정규장 중", "non_trading_day": "휴장일"}
        lines.append(f'{labels[reaction["timing"]]} · {reaction["before"]} 종가 → {reaction["after"]} 종가')
        tesla = reaction["returns"].get("TSLA")
        for symbol, name in BENCHMARKS.items():
            value = reaction["returns"].get(symbol)
            if value is None:
                lines.append(f"- {name} 시세 확인 불가")
            else:
                relative = "" if tesla is None or symbol == "TSLA" else f" · TSLA 상대수익률 {tesla - value:+.2f}%p"
                lines.append(f"- {name} {value:+.2f}%{relative}")
        lines.append("장중 공시의 일간 수익률에는 발표 이전 거래도 포함됩니다. 시장 반응에는 다른 요인도 작용할 수 있습니다.")
    else:
        lines.append("공시 시각 또는 첫 영향 거래일의 확정 종가가 아직 확인되지 않았습니다.")
    lines += ["", "### 공식 정책 발표 전후 정규장 반응", ""]
    policy_event = item.get("policy_reaction", {})
    if policy_event:
        source = policy_event["source"]
        path = policy_event["reaction"]
        lines.append(f'공식 피드 게시 시각 {source["published"]} · [기관 발표]({source["url"]})')
        if path.get("returns"):
            lines.append(f'비교 구간 {path["before"]} → {path["after"]}')
            for symbol, value in path["returns"].items():
                lines.append(f'- {BENCHMARKS[symbol]} {value:+.2f}%')
        else:
            lines.append("첫 영향 거래일의 확정 종가를 기다리는 중이거나 시세 조회에 실패했습니다.")
    else:
        lines.append("정확한 게시 시각을 확인한 주요 공식 발표가 없습니다. 날짜만 공개된 연방관보 자료는 시각 기준 비교에서 제외합니다.")
    return "\n".join(lines)
