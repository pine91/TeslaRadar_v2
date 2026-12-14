"""Exercise the actual report composer with archived research and no network."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from radar import workflow
from radar.quality import STATE

REPORTS = Path(__file__).resolve().parents[1] / "reports"


class ConsensusReport(unittest.IsolatedAsyncioTestCase):
    async def render(self, item):
        with patch.object(workflow, "model", side_effect=TimeoutError):
            return (await workflow.compose({**STATE, "research": item}))["report"]

    async def test_comparison_and_portfolio_summary_agree(self):
        for day in ("2026-12-04", "2026-12-05"):
            with self.subTest(day=day):
                item = json.loads((REPORTS / f"{day}.research.json").read_text("utf-8"))
                report = await self.render(item)
                self.assertIn("| 항목 | 예상 | 실제 |", report)
                summary = report.split("### 실적과 시장 기대")[1].split("###")[0]
                self.assertNotIn("수집 범위 밖", summary)
                self.assertIn("공시 전 기대 대비 실제", summary)

    async def test_no_consensus_holds_judgment(self):
        report = await self.render({})
        self.assertNotIn("| 항목 | 예상 | 실제 |", report)
        self.assertIn("판단을 보류", report)
