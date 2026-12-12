import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import sys


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import collect_jobs  # noqa: E402
import ba_jobs  # noqa: E402
import brave_search  # noqa: E402
import experimentation_jobs  # noqa: E402


class CollectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = collect_jobs.read_json(collect_jobs.PROFILE_PATH)
        cls.discovery = collect_jobs.read_json(collect_jobs.DISCOVERY_PATH)

    def test_parses_advertised_salary(self):
        self.assertEqual(
            collect_jobs.parse_advertised_salary("Salary range 70k - 85k €"),
            (70000, 85000),
        )

    def test_strong_profile_role_scores_higher_than_student_role(self):
        strong = {
            "title": "Senior Product Data Scientist",
            "company": "Example",
            "location": "Hamburg",
            "work_mode": "Hybrid",
            "description": "Experimentation, causal inference, SQL, BigQuery, Python, statistics, product metrics and stakeholder communication in e-commerce.",
        }
        weak = {
            "title": "Working Student Marketing",
            "company": "Example",
            "location": "Hamburg",
            "work_mode": "On-site",
            "description": "Support social media content and event planning.",
        }
        self.assertGreater(
            collect_jobs.score_job(strong, self.profile)["match_score"],
            collect_jobs.score_job(weak, self.profile)["match_score"],
        )

    def test_reindex_preserves_match_evidence_past_the_display_excerpt(self):
        job = collect_jobs.score_job({
            "title": "Analytics Manager", "company": "Example",
            "description": "Job overview. " * 100 + " Experience with BigQuery, SQL, Python, dbt and retail.",
        }, self.profile)
        before = job["match_score"]
        job["description"] = job["description"][:900]
        rebuilt = collect_jobs.score_job(job, self.profile)
        self.assertEqual(rebuilt["match_score"], before)
        self.assertIn("BigQuery", rebuilt["matched_skills"])
        self.assertIn("dbt", rebuilt["skill_gaps"])

    def test_advertised_salary_is_not_overwritten(self):
        job = {
            "title": "Data Analyst",
            "salary_min": 60000,
            "salary_max": 70000,
            "salary_source": "Employer advertised",
        }
        result = collect_jobs.estimate_salary(job)
        self.assertEqual(result["salary_mid"], 65000)
        self.assertEqual(result["salary_confidence"], "high")

    def test_stale_estimate_is_recomputed_from_current_anchor(self):
        job = {
            "title": "Data Scientist",
            "match_score": 70,
            "salary_min": 65000,
            "salary_mid": 72000,
            "salary_max": 79000,
            "salary_source": "Estimate: BA Entgeltatlas 2024 + role/level/fit adjustment",
            "salary_confidence": "medium",
        }
        result = collect_jobs.estimate_salary(job)
        self.assertEqual(
            result["salary_mid"],
            round(collect_jobs.SALARY_BENCHMARKS["data_science"] / 1000) * 1000,
        )
        self.assertIn(str(collect_jobs.ENTGELTATLAS_YEAR), result["salary_source"])
        self.assertEqual(result["salary_confidence"], "medium")

    def test_published_ranges_can_raise_but_never_lower_official_anchor(self):
        def published(title, midpoint):
            return {
                "title": title,
                "salary_mid": midpoint,
                "salary_source": "Employer advertised",
            }

        official = collect_jobs.SALARY_BENCHMARKS["data_science"]
        below = collect_jobs.salary_reference(
            [
                published("Data Scientist", 70000),
                published("Senior Data Scientist", 72000),
                published("Product Data Scientist", 74000),
            ]
        )
        insufficient = collect_jobs.salary_reference(
            [
                published("Data Scientist", 85000),
                published("Senior Data Scientist", 90000),
            ]
        )
        above = collect_jobs.salary_reference(
            [
                published("Data Scientist", 85000),
                published("Senior Data Scientist", 90000),
                published("Product Data Scientist", 95000),
            ]
        )

        self.assertEqual(below["market_salary_reference_eur"], official)
        self.assertFalse(below["published_salary_uplift_applied"])
        self.assertEqual(insufficient["market_salary_reference_eur"], official)
        self.assertFalse(insufficient["published_salary_uplift_applied"])
        self.assertEqual(above["market_salary_reference_eur"], 90000)
        self.assertTrue(above["published_salary_uplift_applied"])

    def test_deadline_and_sixty_day_fallback_move_jobs_to_archive(self):
        base = {
            "title": "Senior Data Analyst",
            "company": "Example",
            "location": "Hamburg",
            "work_mode": "Hybrid",
            "url": "https://example.com/jobs/123",
            "description": "SQL, Python, experimentation and product analytics",
        }
        jobs = [
            {**base, "title": "Senior Data Analyst", "url": "https://example.com/jobs/1", "application_deadline": "2026-07-31", "last_seen": "2026-08-20"},
            {**base, "title": "Product Data Analyst", "url": "https://example.com/jobs/2", "last_seen": "2026-06-01"},
            {**base, "title": "Marketing Data Analyst", "url": "https://example.com/jobs/3", "last_seen": "2026-08-20"},
        ]
        output = collect_jobs.build_output(
            jobs,
            self.profile,
            "test",
            [],
            target_date=date(2026, 9, 1),
        )
        self.assertEqual(len(output["jobs"]), 1)
        self.assertEqual(len(output["archived_jobs"]), 2)
        self.assertTrue(all(job["archive_reason"] for job in output["archived_jobs"]))

    def test_application_links_archive_closed_and_reused_urls(self):
        today = date(2026, 12, 12)
        url = "https://example.com/jobs/data-analyst"
        job = {"url": url, "title": "Senior Data Analyst", "company": "Example",
               "last_verified": "2026-12-11"}
        fetcher = Mock(spec=collect_jobs.Fetcher)
        for response, reason in [
            (HTTPError(url, 410, "Gone", {}, None), "HTTP 410"),
            (("https://example.com/careers", "<h1>Careers</h1>"), "redirects"),
            ((url, "<h1>Senior Data Analyst</h1><p>This job has expired.</p>"), "closed"),
            ((url, "<h1>Logistics Pricing Specialist</h1><p>Apply now</p>"), "different vacancy"),
        ]:
            with self.subTest(reason=reason):
                fetcher.get.side_effect = response if isinstance(response, Exception) else None
                if isinstance(response, tuple):
                    fetcher.get.return_value = response
                checked = collect_jobs.verify_application(job, fetcher, today, self.discovery)
                self.assertIn(reason, collect_jobs.archive_reason(checked, today, 60))

    def test_search_hit_does_not_refresh_confirmation_after_temporary_error(self):
        today = date(2026, 12, 12)
        url = "https://example.com/jobs/data-analyst"
        fetcher = Mock(spec=collect_jobs.Fetcher)
        fetcher.get.side_effect = HTTPError(url, 503, "Unavailable", {}, None)
        candidate = {"url": url, "title": "Senior Data Analyst", "company": "Example",
                     "last_seen": today.isoformat(), "last_verified": "2026-10-13"}
        checked = collect_jobs.verify_application(candidate, fetcher, today, self.discovery)
        self.assertEqual(checked["last_verified"], "2026-10-13")
        self.assertIn("Last confirmed", collect_jobs.archive_reason(checked, today, 60))

    def test_experimentation_board_is_replaced_with_verified_employer_link(self):
        today = date(2026, 12, 12)
        board = "https://experimentationjobs.com/job/example/"
        employer = "https://example.com/jobs/senior-data-analyst"
        fetcher = Mock(spec=collect_jobs.Fetcher)
        fetcher.get.side_effect = [
            (board, f'<a href="https://example.com/jobs/other">Other</a>'
                    f'<div class="application_details"><a href="{employer}?utm_source=board">Apply</a></div>'),
            (employer, '<h1>Senior Data Analyst</h1><p>Your tasks include SQL. Apply now.</p>'),
        ]
        candidate = {"url": board, "title": "Senior Data Analyst", "company": "Example",
                     "discovery_source": "Experimentation Jobs"}
        checked = collect_jobs.verify_application(candidate, fetcher, today, self.discovery)
        self.assertFalse(collect_jobs.is_direct_application_url(candidate))
        self.assertEqual(checked["url"], employer)
        self.assertEqual(checked["last_verified"], today.isoformat())

    def test_level_comes_from_job_title_and_estimates_are_wider(self):
        junior = collect_jobs.estimate_salary({
            "title": "Junior Data Analyst", "description": "Reports to the Senior Analytics Manager.",
        })
        senior = collect_jobs.estimate_salary({"title": "Senior Data Analyst"})
        self.assertLess(junior["salary_mid"], senior["salary_mid"])
        self.assertLessEqual(senior["salary_min"], senior["salary_mid"] * 0.83)
        self.assertGreaterEqual(senior["salary_max"], senior["salary_mid"] * 1.17)
        self.assertEqual(collect_jobs.infer_level({"title": "Analytics Manager"}), "manager")

    def test_application_deadline_is_extracted_from_description(self):
        job = {"description": "Application deadline: 23 August 2026"}
        self.assertEqual(
            collect_jobs.extract_application_deadline(job),
            "2026-08-23",
        )
        self.assertEqual(
            collect_jobs.extract_application_deadline({"description": "Bewerbung bis spätestens 14.12.2026."}),
            "2026-12-14",
        )
        self.assertEqual(collect_jobs.extract_application_deadline({
            "validThrough": "2126-12-09T23:59:59+00:00",
            "description": "Applications close soon.",
        }), "")

    def test_aggregators_and_search_pages_are_not_application_links(self):
        self.assertFalse(
            collect_jobs.is_direct_application_url(
                {"url": "https://www.stepstone.de/jobs/data-scientist/in-hamburg"}
            )
        )
        self.assertFalse(
            collect_jobs.is_direct_application_url(
                {"url": "https://gute-jobs.de/viewjob-example"}
            )
        )
        repaired = collect_jobs.repair_application_url(
            {
                "url": "https://gute-jobs.de/viewjob-example",
                "ba_reference": "12336-example-S",
            }
        )
        self.assertEqual(
            repaired["url"],
            "https://www.arbeitsagentur.de/jobsuche/jobdetail/12336-example-S",
        )
        self.assertFalse(
            collect_jobs.job_matches_preferences(
                {
                    "title": "Data Scientist",
                    "company": "Example",
                    "description": "Python analytics",
                    "location": "Hamburg",
                    "url": "https://example.com/jobs",
                    "discovery_source": "Company search page; verify role availability",
                },
                self.discovery,
            )
        )

    def test_hamburg_jobs_receive_map_coordinates(self):
        position = collect_jobs.map_position(
            {"title": "Data Analyst", "company": "Example", "location": "Hamburg"}
        )
        self.assertIsNotNone(position)
        self.assertAlmostEqual(position["latitude"], 53.55, delta=0.02)

    def test_multilingual_duplicates_are_collapsed(self):
        jobs = [
            {
                "title": "Senior Data Scientist — Search Engine",
                "company": "ABOUT YOU",
                "url": "https://example.com/en/job",
                "description": "Longer canonical description",
                "discovery_source": "Official career page",
                "last_verified": "2026-07-18",
                "freshness": "Employer page checked 2026-07-18",
            },
            {
                "title": "Senior Data Scientist (m/w/d) - Search Engine - onsite in Hamburg or Berlin",
                "company": "ABOUT YOU",
                "url": "https://example.com/de/job",
                "description": "Duplicate",
                "discovery_source": "Brave Search API — one daily query",
                "freshness": "Brave query 2026-07-20",
            },
        ]
        result = collect_jobs.deduplicate(jobs)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["url"], "https://example.com/en/job")
        self.assertEqual(result[0]["last_verified"], "2026-07-18")
        self.assertEqual(result[0]["freshness"], "Employer page checked 2026-07-18")

    def test_duplicate_merge_preserves_work_mode_evidence(self):
        jobs = [
            {
                "title": "Data Analyst",
                "company": "Example",
                "url": "https://example.com/job",
                "description": "Long live description " * 20,
                "work_mode": "",
                "discovery_source": "Official career page",
            },
            {
                "title": "Data Analyst",
                "company": "Example",
                "url": "https://example.com/job",
                "description": "Snapshot",
                "work_mode": "Hybrid",
                "discovery_source": "Official career page",
            },
        ]
        self.assertEqual(collect_jobs.deduplicate(jobs)[0]["work_mode"], "Hybrid")

    def test_shared_tchibo_board_uses_company_alias_before_domain(self):
        company = brave_search.infer_company(
            "Corporate Development Manager — Maxingvest",
            "Maxingvest role",
            "https://www.tchibo-karriere.de/jobs/123",
            self.discovery,
        )
        self.assertEqual(company, "Maxingvest")

    def test_brave_accepts_only_official_job_detail_pages(self):
        self.assertTrue(
            brave_search.is_company_application_url(
                "https://applike-group.com/jobs/1234/",
                "applike group",
                self.discovery,
            )
        )
        self.assertFalse(
            brave_search.is_company_application_url(
                "https://www.stepstone.de/jobs/data-scientist",
                "applike group",
                self.discovery,
            )
        )

    def test_offline_output_has_unique_ids_and_required_fields(self):
        seed = collect_jobs.read_json(collect_jobs.SEED_PATH)
        output = collect_jobs.build_output(seed["jobs"], self.profile, "test", [])
        ids = [job["id"] for job in output["jobs"]]
        self.assertEqual(len(ids), len(set(ids)))
        for job in output["jobs"]:
            for field in [
                "title",
                "company",
                "url",
                "match_score",
                "salary_min",
                "salary_mid",
                "salary_max",
                "work_mode_fit",
                "work_mode_note",
            ]:
                self.assertIn(field, job)

    def test_preferences_retain_on_site_roles_but_block_industries(self):
        base = {
            "title": "Senior Data Scientist",
            "company": "Airbus Commercial",
            "description": "Product analytics for commercial aircraft",
            "location": "Hamburg",
            "url": "https://example.com/job",
        }
        self.assertTrue(
            collect_jobs.job_matches_preferences(
                {**base, "work_mode": "Hybrid"}, self.discovery
            )
        )
        self.assertTrue(
            collect_jobs.job_matches_preferences(
                {**base, "work_mode": "On-site"}, self.discovery
            )
        )
        self.assertFalse(
            collect_jobs.job_matches_preferences(
                {
                    **base,
                    "company": "Airbus Defence",
                    "work_mode": "Hybrid",
                },
                self.discovery,
            )
        )
        self.assertFalse(
            collect_jobs.job_matches_preferences(
                {
                    **base,
                    "company": "Bauer Media Group",
                    "work_mode": "Hybrid",
                },
                self.discovery,
            )
        )

    def test_preferences_exclude_engineer_job_titles(self):
        base = {
            "company": "Example",
            "description": "Product analytics with an engineering team",
            "location": "Hamburg",
            "url": "https://example.com/job",
        }
        self.assertFalse(
            collect_jobs.job_matches_preferences(
                {**base, "title": "Senior Analytics Engineer"}, self.discovery
            )
        )
        self.assertTrue(
            collect_jobs.job_matches_preferences(
                {**base, "title": "Senior Product Analyst"}, self.discovery
            )
        )

    def test_preferences_require_relevant_scientist_title_qualifier(self):
        base = {
            "company": "Example",
            "description": "Research role using Python and stakeholder management",
            "location": "Hamburg",
            "url": "https://example.com/job",
        }
        self.assertFalse(
            collect_jobs.job_matches_preferences(
                {**base, "title": "Research Scientist Skin Microbiome"},
                self.discovery,
            )
        )
        for title in [
            "Senior Data Scientist",
            "Experimentation Scientist",
            "Research Scientist — Causal Inference",
        ]:
            with self.subTest(title=title):
                self.assertTrue(
                    collect_jobs.job_matches_preferences(
                        {**base, "title": title}, self.discovery
                    )
                )

    def test_work_mode_fit_is_labelled_without_filtering(self):
        base = {
            "title": "Senior Data Scientist",
            "company": "Example",
            "description": "Product analytics",
            "location": "Hamburg",
        }
        hybrid = collect_jobs.assess_work_mode_fit(
            {**base, "work_mode": "Hybrid"}, self.discovery
        )
        unknown = collect_jobs.assess_work_mode_fit(
            {**base, "work_mode": ""}, self.discovery
        )
        onsite = collect_jobs.assess_work_mode_fit(
            {**base, "work_mode": "On-site"}, self.discovery
        )
        self.assertEqual(hybrid["work_mode_fit"], "fit")
        self.assertEqual(unknown["work_mode_fit"], "unclear")
        self.assertEqual(onsite["work_mode_fit"], "mismatch")

    def test_page_parser_extracts_javascript_location_links(self):
        parser = collect_jobs.PageParser()
        parser.feed(
            "<tr onclick=\"window.location.href='/?page=home&amp;action=view&amp;id=1'\">"
        )
        self.assertEqual(parser.links, ["/?page=home&action=view&id=1"])

    def test_page_parser_ignores_css_and_regular_scripts(self):
        parser = collect_jobs.PageParser()
        parser.feed(
            "<style>.job { color: red }</style><script>tracking()</script>"
            "<h1>Data Analyst</h1><p>SQL and Python</p>"
        )
        self.assertEqual(parser.page_text, "Data Analyst SQL and Python")

    def test_description_starts_at_second_repeated_role_heading(self):
        page = "Data Analyst Navigation Data Analyst SQL Python experimentation"
        self.assertEqual(
            collect_jobs.focused_page_description(page, "Data Analyst"),
            "Data Analyst SQL Python experimentation",
        )

    def test_brave_daily_guard_skips_after_budget_is_used(self):
        today = date(2026, 7, 20)
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            brave_search.write_state(
                {
                    "request_date_utc": today.isoformat(),
                    "request_count": self.discovery["daily_request_limit"],
                    "daily_attempted_queries": self.discovery["daily_queries"],
                },
                state_path,
            )
            jobs, status = brave_search.search_once_daily(
                self.discovery,
                state_path=state_path,
                target_date=today,
            )
        self.assertEqual(jobs, [])
        self.assertIn("budget already used", status)

    def test_brave_uses_only_remaining_daily_budget(self):
        today = date(2026, 7, 20)
        queries = self.discovery["daily_queries"]
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            brave_search.write_state(
                {
                    "request_date_utc": today.isoformat(),
                    "request_count": 1,
                    "query": queries[0],
                    "bootstrap_completed_at": "2026-07-20T12:00:00+00:00",
                    "bootstrap_request_count": 6,
                    "bootstrap_attempted_queries": queries[1:7],
                },
                state_path,
            )
            with (
                patch.object(brave_search, "read_api_key", return_value="test"),
                patch.object(brave_search, "request_query", return_value=[]) as request,
            ):
                brave_search.search_once_daily(
                    self.discovery,
                    state_path=state_path,
                    target_date=today,
                )
            state = brave_search.read_state(state_path)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(state["request_count"], 4)

    def test_brave_bootstrap_cannot_run_twice(self):
        today = date(2026, 7, 20)
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            brave_search.write_state(
                {"bootstrap_completed_at": "2026-07-20T12:00:00+00:00"},
                state_path,
            )
            jobs, status = brave_search.bootstrap_queries(
                self.discovery,
                state_path=state_path,
                target_date=today,
            )
        self.assertEqual(jobs, [])
        self.assertIn("already completed", status)

    def test_experimentation_jobs_parser_and_region_filter(self):
        payload = json.dumps(
            {
                "html": """
                <li class="job_listing job-type-remote">
                  <a href="https://experimentationjobs.com/job/example/">
                    <div class="position"><h3>Senior Product Data Analyst</h3>
                    <div class="company"><strong>Example GmbH</strong></div></div>
                    <div class="location">Germany (Remote)</div>
                    <ul class="meta"><li class="job-type remote">Remote</li>
                    <li class="date"><time datetime="2026-07-20">Today</time></li></ul>
                  </a>
                </li>
                """
            }
        )
        listings = experimentation_jobs.parse_listing_payload(payload)
        config = collect_jobs.read_json(collect_jobs.SOURCES_PATH)[
            "experimentation_jobs"
        ]
        jobs = experimentation_jobs.normalize_listings(
            listings, config, self.discovery, "2026-07-20"
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "Example GmbH")
        self.assertEqual(jobs[0]["work_mode"], "Remote")

    def test_experimentation_jobs_retains_region_locked_remote_for_labelling(self):
        config = collect_jobs.read_json(collect_jobs.SOURCES_PATH)[
            "experimentation_jobs"
        ]
        listing = {
            "title": "Senior Data Analyst",
            "company": "Example",
            "location": "USA (Remote)",
            "work_mode": "Remote",
            "url": "https://experimentationjobs.com/job/example/",
            "date_posted": "2026-07-20",
        }
        jobs = experimentation_jobs.normalize_listings(
            [listing], config, self.discovery, "2026-07-20"
        )
        self.assertEqual(len(jobs), 1)
        listing["location"] = "Remote"
        jobs = experimentation_jobs.normalize_listings(
            [listing], config, self.discovery, "2026-07-20"
        )
        self.assertEqual(len(jobs), 1)

    def test_ba_detail_normalization_requires_home_work_signal(self):
        detail = {
            "stellenangebotsTitel": "Senior Data Analyst",
            "arbeitgeber": "Example GmbH",
            "arbeitsorte": [{"ort": "Hamburg", "land": "Deutschland"}],
            "arbeitszeitmodelle": ["VOLLZEIT", "HEIM_TELEARBEIT"],
            "stellenangebotsBeschreibung": "SQL und Experimente",
            "referenznummer": "10000-123-S",
        }
        job = ba_jobs.normalize_detail(detail, {}, "2026-07-20")
        self.assertEqual(job["work_mode"], "Hybrid")
        self.assertIn("Hamburg", job["location"])
        self.assertIn("10000-123-S", job["url"])


if __name__ == "__main__":
    unittest.main()
