"""Fund-manager research questions and an operating-income sensitivity table."""

SCENARIOS = (
    ("하방", -0.05, -0.01),
    ("공시 기준", 0.0, 0.0),
    ("상방", 0.05, 0.01),
)


def portfolio_report(financials: dict, market: dict, *, has_consensus: bool = False) -> str:
    lines = ["## 펀드매니저 관점", ""]
    latest = financials.get("latest") or {}
    metrics = financials.get("metrics", {})
    revenue = metrics.get("revenue", {}).get("current")
    operating_income = metrics.get("operating_income", {}).get("current")
    quote = market.get("quotes", {}).get("TSLA", {})
    close = quote.get("close")

    lines += [
        "### 실적과 시장 기대", "",
        "전년 동기 비교는 기업의 실적 변화를 보여줍니다. "
        + ("시장 기대와의 차이는 앞의 ‘공시 전 기대 대비 실제’ 표에 있는 항목에 한해 비교합니다."
           if has_consensus else
           "발표 전 예상치와 실제치를 함께 확인하지 못해 시장 기대 대비 상회·하회 판단을 보류합니다."),
        "",
        "### 실적 민감도", "",
    ]
    if latest and revenue and operating_income is not None:
        base_margin = operating_income / revenue
        lines += [
            f'{latest["period_end"]} 종료 회계기간의 공시 실적을 기준으로 매출과 영업이익률을 '
            "동시에 바꿔 봅니다. 가정은 스트레스 테스트용이며 미래 실적과 발생 확률을 추정하지 않습니다.",
            "", "| 시나리오 | 매출 변화 가정 | 영업이익률 변화 가정 | 영업이익률 | 영업이익 (백만 USD) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for name, revenue_change, margin_change in SCENARIOS:
            margin = base_margin + margin_change
            income = revenue * (1 + revenue_change) * margin
            lines.append(
                f"| {name} | {revenue_change:+.0%} | {margin_change * 100:+.0f}%p | "
                f"{margin:.2%} | {income / 1_000_000:,.0f} |"
            )
        lines += [
            "", "판매량·판매가격 변화는 매출 가정으로, 관세·원가·가격 인센티브 변화는 마진 가정으로 "
            "검토합니다. 자본지출 증감은 잉여현금흐름을 따로 비교합니다.",
        ]
    else:
        lines.append("SEC 공시의 매출 또는 영업이익을 확인하지 못해 민감도 계산을 보류합니다.")

    lines += ["", "### 가격에 반영된 기대와 포트폴리오", ""]
    if close is not None:
        lines.append(f'확인된 TSLA 정규장 종가는 {market.get("session", "거래일 미확인")} 기준 ${close:,.2f}입니다.')
    lines += [
        "현재 가격에 반영된 성장률을 판단하려면 향후 현금흐름, 할인율과 장기 성장률 추정이 필요합니다. "
        "이 보고서는 내재가치와 기대수익률 계산을 보류합니다.",
        "",
        "비중 검토에는 현재 TSLA 보유 비중, 벤치마크 비중, 다른 기술주와 겹치는 위험, "
        "펀드의 종목 한도와 거래비용이 필요합니다. 펀드별 입력이 없어 적정 비중 판단을 보류합니다.",
        "",
        "다음 검토에서는 새로 확인된 예상치와 실적의 차이, 주가 반응, "
        "판매량·마진·자본지출 가정을 바꿀 정책 발표를 확인합니다.",
    ]
    return "\n".join(lines)
