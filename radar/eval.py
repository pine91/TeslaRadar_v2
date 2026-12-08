"""Regression checks for citation and price tables. Run with python -m radar.eval."""
from radar.workflow import check_report, market_table

VALID = "정부의 정책 여부를 확인했다. 구체적인 적용 범위는 추가 검토할 필요가 있다. [S1]"

if __name__ == "__main__":
    assert not check_report(VALID, 1)
    assert check_report(VALID.replace("[S1]", "[S2]"), 1)
    assert check_report(VALID + " https://example.org", 1)
    assert check_report(VALID + " 지금 매수", 1)
    assert check_report(VALID.replace("[S1]", ""), 1)
    assert "확인 불가" in market_table({})
    sample = {"quotes": {
        "TSLA": {"previous_close": 200, "close": 204, "volume": 100, "return_pct": 2},
        "^IXIC": {"previous_close": 100, "close": 101, "volume": 100, "return_pct": 1},
    }}
    assert "+1.00%p" in market_table(sample)
    print("TeslaRadar guardrail and market-table checks passed")
