"""Tesla consolidated US GAAP data from SEC EDGAR."""
import asyncio
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

BASE = "https://data.sec.gov"
CIK = "0001318605"
ET = ZoneInfo("America/New_York")
METRICS = {
    "revenue": ("매출", ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")),
    "gross_profit": ("매출총이익", ("GrossProfit",)),
    "operating_income": ("영업이익", ("OperatingIncomeLoss",)),
    "net_income": ("지배기업 귀속 순이익", ("NetIncomeLoss",)),
    "operating_cash_flow": ("영업활동 현금흐름", ("NetCashProvidedByUsedInOperatingActivities",)),
    "capex": ("유형자산 취득액", ("PaymentsToAcquirePropertyPlantAndEquipment",)),
    "cash": ("현금 및 현금성자산", ("CashAndCashEquivalentsAtCarryingValue",)),
}
FLOWS = {"operating_cash_flow", "capex", "fcf"}


def _filings(recent: dict, today: date) -> list[dict]:
    fields = ("form", "reportDate", "filingDate", "accessionNumber", "primaryDocument")
    records = []
    for index, (form, end, filed, accession, document) in enumerate(zip(*(recent[key] for key in fields), strict=True)):
        if form not in {"10-K", "10-Q", "10-K/A", "10-Q/A"} or not all((end, filed, accession, document)):
            continue
        if date.fromisoformat(end) > today or date.fromisoformat(filed) > today:
            continue
        accepted = recent.get("acceptanceDateTime", [])
        records.append({"accepted_at": accepted[index] if index < len(accepted) else None, "form": form, "period_end": end, "filed": filed, "accession": accession,
                        "url": f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}/{document}"})
    return sorted(records, key=lambda r: (r["period_end"], r["filed"], r["accession"]), reverse=True)


def _value(facts: dict, tags: tuple[str, ...], accessions: list[str], end: date, start: date | None, unit: str = "USD"):
    for accession in accessions:
        for tag in tags:
            values = {r["val"] for r in facts.get(tag, {}).get("units", {}).get(unit, [])
                      if r.get("accn") == accession and r.get("end") == end.isoformat()
                      and r.get("start") == (start.isoformat() if start else None)}
            if len(values) == 1:
                return next(iter(values)), accession
    return None, None


def _snapshot(filings: list[dict], facts: dict, year: int) -> dict:
    if not filings:
        return {"year": year, "latest": None, "annual": None}
    latest = filings[0]
    annual = next((r for r in filings if r["form"] == "10-K"), None)
    annual_amendment = next((r for r in filings if r["form"] == "10-K/A"
                             and annual and r["period_end"] == annual["period_end"]), None)
    same_period = [r for r in filings if r["period_end"] == latest["period_end"]]
    accessions = [r["accession"] for r in same_period]
    end = date.fromisoformat(latest["period_end"])
    prior_end = end.replace(year=end.year - 1)
    quarter = latest["form"].startswith("10-Q")
    values = {}
    used = set()
    for key, (_, tags) in METRICS.items():
        months = 3 if quarter and key not in FLOWS else end.month
        start = date(end.year, end.month - months + 1, 1) if key != "cash" else None
        prior_start = start.replace(year=start.year - 1) if start else None
        current, current_accn = _value(facts, tags, accessions, end, start)
        prior, prior_accn = _value(facts, tags, accessions, prior_end, prior_start)
        used.update(a for a in (current_accn, prior_accn) if a)
        values[key] = {"current": current, "prior": prior}

    def ratio(side: str, key: str):
        rev, value = values["revenue"][side], values[key][side]
        return round(100 * value / rev, 4) if rev and value is not None else None

    def cash_flow(side: str):
        ocf, capex = (values[key][side] for key in ("operating_cash_flow", "capex"))
        return ocf - capex if ocf is not None and capex is not None else None

    values["operating_margin"] = {side: ratio(side, "operating_income") for side in ("current", "prior")}
    values["fcf"] = {side: cash_flow(side) for side in ("current", "prior")}
    eps, eps_accession = _value(facts, ("EarningsPerShareDiluted",), accessions, end,
                                date(end.year, end.month - 2 if quarter else 1, 1), "USD/shares")
    if eps_accession:
        used.add(eps_accession)
        values["eps_gaap_diluted"] = {"current": eps}
    return {"year": year, "latest": latest, "annual": annual, "prior_end": prior_end.isoformat(),
            "annual_amendment": annual_amendment, "financial_period": f"{end.month}개월 누계" if quarter else "연간",
            "metrics": values, "value_sources": [
                r for r in same_period if r["accession"] in used and r != latest
            ]}


def _earnings_events(recent: dict, today: date) -> list[dict]:
    fields = ("form", "reportDate", "accessionNumber", "primaryDocument", "acceptanceDateTime", "items")
    events = []
    for form, day, accession, document, accepted, items in zip(*(recent.get(key, []) for key in fields)):
        if form == "8-K" and "2.02" in items.split(",") and day and date.fromisoformat(day) <= today:
            root = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}"
            events.append({"form": form, "date": day, "accession": accession, "accepted_at": accepted,
                           "url": f"{root}/{document}"})
    return events


async def financial_snapshot() -> dict:
    """Fetch official Tesla SEC filings and aligned current/prior US GAAP values."""
    today = datetime.now(ET).date()
    headers = {"User-Agent": os.getenv("SEC_USER_AGENT", "TeslaRadar research (local financial analysis)")}
    try:
        async with httpx.AsyncClient(timeout=22, headers=headers) as client:
            submissions, companyfacts = await asyncio.gather(
                client.get(f"{BASE}/submissions/CIK{CIK}.json"),
                client.get(f"{BASE}/api/xbrl/companyfacts/CIK{CIK}.json"),
                return_exceptions=True,
            )
        if isinstance(submissions, Exception):
            raise submissions
        submissions.raise_for_status()
        recent = submissions.json()["filings"]["recent"]
        filings = _filings(recent, today)
        events = _earnings_events(recent, today)[:12]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return {"year": today.year, "latest": None, "error": f"SEC 공시 조회 실패 ({type(exc).__name__})"}
    try:
        if isinstance(companyfacts, Exception):
            raise companyfacts
        companyfacts.raise_for_status()
        facts = companyfacts.json()["facts"]["us-gaap"]
        return {**_snapshot(filings, facts, today.year), "earnings_events": events}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return {**_snapshot(filings, {}, today.year), "earnings_events": events,
                "error": f"SEC XBRL 수치 조회 실패 ({type(exc).__name__})"}


def financial_report(snapshot: dict) -> str:
    lines = ["## 테슬라 SEC 공식 재무공시", ""]
    latest = snapshot.get("latest")
    if not latest:
        return "\n".join(lines + [snapshot.get("error", "최신 정기공시를 확인하지 못했습니다.")])

    def link(filing):
        return f'[{filing["form"]} SEC 원문]({filing["url"]})'

    end = latest["period_end"]
    lines += [
        f'최신 정기공시 {link(latest)} · 회계기간 종료 {end} · 제출 {latest["filed"]}',
        f'전년 비교 기준일 {snapshot["prior_end"]} · 단위 백만 달러, 영업이익률은 %',
    ]
    if int(end[:4]) != snapshot["year"]:
        lines.append(f'{snapshot["year"]}년 회계기간에 해당하는 정기공시는 확인되지 않았습니다. 가장 최근 제출분을 표시합니다.')
    annual = snapshot.get("annual")
    if annual and annual != latest:
        lines.append(f'최근 연차보고서 {link(annual)} · 회계기간 종료 {annual["period_end"]} · 제출 {annual["filed"]}')
    amendment = snapshot.get("annual_amendment")
    if amendment and amendment != latest:
        lines.append(f'연차보고서 수정본 {link(amendment)} · 제출 {amendment["filed"]}')
    for filing in snapshot["value_sources"]:
        lines.append(f'일부 수치가 확인된 동일 회계기간 공시 {link(filing)} · 제출 {filing["filed"]}')
    if snapshot.get("error"):
        lines.append(snapshot["error"])
    values = snapshot["metrics"]
    lines += ["", "| 지표 | 기간 | 공시 기간 | 전년 같은 기간 | 전년 대비 |",
              "| --- | --- | ---: | ---: | ---: |"]
    labels = {key: label for key, (label, _) in METRICS.items()}
    labels.update(operating_margin="영업이익률", fcf="잉여현금흐름(계산)")
    for key, label in labels.items():
        now, before = (values[key][side] for side in ("current", "prior"))
        margin = key == "operating_margin"
        period = ("기말" if key == "cash" else snapshot["financial_period"] if key in FLOWS
                  else "분기" if latest["form"].startswith("10-Q") else "연간")
        formatted = ["—" if amount is None else f"{amount:.2f}%" if margin
                     else f"{amount / 1_000_000:,.0f}" for amount in (now, before)]
        change = "—"
        if now is not None and before is not None:
            if margin:
                change = f"{now - before:+.2f}%p"
            elif before > 0:
                change = f"{(now - before) / before * 100:+.2f}%"
        lines.append(f"| {label} | {period} | {formatted[0]} | {formatted[1]} | {change} |")
    lines += [
        "", "잉여현금흐름은 영업활동 현금흐름에서 유형자산 취득액을 뺀 값입니다.",
        "관세와 원가 변화는 영업이익률, 전기차 보조금·세액공제 변화는 매출, 설비투자와 자금 부담은 영업현금흐름과 잉여현금흐름을 함께 봅니다. 공시 수치에는 여러 요인이 반영돼 개별 정책의 효과는 별도 근거가 필요합니다.",
    ]
    return "\n".join(lines)
