"""Reproducible local evaluation, optionally using live Ollama embeddings."""
import argparse
import asyncio
import json
import math
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_openai import OpenAIEmbeddings

from radar import workflow
from radar.evidence import digest, hybrid_order, matches_topic
from radar.financials import _value
from radar.ops import audit_record

CORPUS = {
    "us": {"category": "US", "title": "IRS ends clean vehicle tax credit", "summary": "Federal 30D vehicle purchase incentive"},
    "eu": {"category": "EU", "title": "EU countervailing duty for China-built electric vehicles", "summary": "Tesla Shanghai import tariffs"},
    "cn": {"category": "China", "title": "China new energy vehicle purchase tax reduction", "summary": "NEV incentive and tax cap"},
    "fed": {"category": "Monetary policy", "title": "Federal Reserve policy rate decision", "summary": "FOMC monetary policy"},
    "sec": {"category": "Tesla", "title": "Tesla 10-Q consolidated quarterly results", "summary": "Operating cash flow and capital expenditure"},
    "power": {"category": "Energy", "title": "EU gas storage capacity", "summary": "Natural gas reserves and winter demand"},
    "market": {"category": "Markets", "title": "Technology stocks rise as bond yields fall", "summary": "Nasdaq and market sentiment"},
    "rival": {"category": "Autos", "title": "Competitor reports electric vehicle deliveries", "summary": "Vehicle price competition"},
}
CASES = (
    ("US IRS 30D credit eligibility", "us"),
    ("European Commission anti-subsidy duties Tesla Shanghai", "eu"),
    ("China NEV purchase tax cap", "cn"),
    ("FOMC interest rate outlook", "fed"),
    ("Tesla SEC 10-Q operating cash flows", "sec"),
    ("European gas reserves winter", "power"),
)
WINDOW = {"start": "2026-12-03T07:00:00+00:00", "end": "2026-12-04T07:00:00+00:00"}
ITEM = {"category": "SEC", "title": "Filing [S99] <script>", "official": True,
        "url": "https://www.sec.gov/", "published": "2026-12-04T01:00:00+00:00"}
STATE = {"market": {}, "financials": {}, "news": WINDOW, "notes": {}, "warnings": [],
         "sources": [ITEM], "date_kst": "2026-12-04"}


class QualityTests(unittest.IsolatedAsyncioTestCase):
    def test_digest_uses_source_title_and_assigned_id(self):
        report = digest([ITEM], WINDOW, True)
        self.assertIn("Filing", report)
        self.assertIn(" [S1]", report)
        self.assertNotIn("<script>", report)

    def test_digest_excludes_unverified_dates_and_links(self):
        for update in ({"published": "2026-12-04"},
                       {"published": "2026-12-02T07:00:00+00:00"},
                       {"url": "http://example.com"}):
            self.assertNotIn("Filing", digest([{**ITEM, **update}], WINDOW, False))

    def test_lexical_fallback_rank(self):
        for query, expected in CASES:
            with self.subTest(query=query):
                self.assertIn(expected, hybrid_order(CORPUS, [], query)[:3])

    def test_sec_value_requires_accession_and_period(self):
        facts = {"X": {"units": {"USD": [
            {"accn": "2026q3", "start": "2026-07-01", "end": "2026-09-30", "val": 28_046_000_000},
            {"accn": "2026q3", "start": "2026-01-01", "end": "2026-09-30", "val": 78_670_000_000},
            {"accn": "2025q3", "start": "2026-07-01", "end": "2026-09-30", "val": 1},
        ]}}}
        from datetime import date
        self.assertEqual(_value(facts, ("X",), ["2026q3"], date(2026, 9, 30), date(2026, 7, 1)),
                         (28_046_000_000, "2026q3"))

    def test_translation_checks_counts_and_numbers(self):
        en = "Official reporting showed 28.05 billion USD in quarterly revenue. [S1]"
        ko = "공식 보고서는 이번 분기 매출이 28.05 십억 달러였다고 발표했습니다. [S1]"
        self.assertTrue(workflow.translation_valid(en, ko, 1))
        self.assertFalse(workflow.translation_valid(en, ko.replace("28.05", "28.50"), 1))
        self.assertFalse(workflow.translation_valid(en, ko + " [S1]", 1))

    async def test_model_outage_preserves_both_evidence_sections(self):
        async def fail(_):
            raise TimeoutError
        with patch.object(workflow, "model", return_value=SimpleNamespace(ainvoke=fail)):
            result = await workflow.compose(STATE)
        for key in ("report", "original_report"):
            self.assertIn("Filing", result[key])
            self.assertIn(" [S1]", result[key])
        self.assertTrue(result["warnings"])

    async def test_translation_outage_preserves_english_analysis(self):
        sentence = "The filing is available for supervisory review. It includes quarterly results. [S1]"
        async def invoke(request):
            if request[0][1].startswith("Translate"):
                raise TimeoutError
            return SimpleNamespace(text=sentence)
        with patch.object(workflow, "model", return_value=SimpleNamespace(ainvoke=invoke)):
            result = await workflow.compose(STATE)
        self.assertIn(sentence, result["original_report"])
        self.assertIn("Filing", result["report"])
        self.assertTrue(result["warnings"])

    def test_topic_rejects_unrelated_search_results(self):
        self.assertFalse(matches_topic({"category": "미국 정책", "title": "Hyosung Heavy Union Ends Full Strike"}))
        self.assertFalse(matches_topic({"category": "Tesla", "title": "Top AI firms in robotics"}))
        self.assertTrue(matches_topic({"category": "Tesla", "title": "Tesla quarterly deliveries"}))

    def test_model_prices_are_not_published_with_model_citations(self):
        self.assertTrue(workflow.narrative_defects(
            "Tesla closed at $424.76 following an unidentified economic event. [S1]", 1))

    def test_audit_marks_partial(self):
        record = json.loads(audit_record("2026-12-04", {"warnings": ["source unavailable"]}, 1.25))
        self.assertEqual(record["status"], "partial")
        self.assertEqual(record["elapsed_seconds"], 1.25)


async def compare_embeddings():
    embed = OpenAIEmbeddings(model=os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b"),
                            base_url=os.getenv("EMBED_URL", "http://127.0.0.1:11434/v1"),
                            api_key="local", check_embedding_ctx_length=False)
    names = list(CORPUS)
    vectors = await embed.aembed_documents([
        f'{row["category"]} {row["title"]} {row["summary"]}' for row in CORPUS.values()
    ] + [query for query, _ in CASES])
    ranks = {"semantic": [], "hybrid": []}
    for (query, relevant), vector in zip(CASES, vectors[len(names):]):
        def similarity(i):
            other = vectors[i]
            return sum(x * y for x, y in zip(vector, other)) / (math.hypot(*vector) * math.hypot(*other))
        baseline = [names[i] for i in sorted(range(len(names)), key=similarity, reverse=True)]
        fused = hybrid_order(CORPUS, baseline, query)
        ranks["semantic"].append(baseline.index(relevant) + 1)
        ranks["hybrid"].append(fused.index(relevant) + 1)
    print(json.dumps({name: {"hit_at_1": sum(rank == 1 for rank in values),
                             "hit_at_3": sum(rank <= 3 for rank in values),
                             "mrr": round(sum(1 / rank for rank in values) / len(values), 3),
                             "query_count": len(values)} for name, values in ranks.items()}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-embeddings", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(QualityTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.live_embeddings:
        asyncio.run(compare_embeddings())
