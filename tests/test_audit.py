import unittest
from pathlib import Path

from fleet.audit import audit
from fleet.inventory import Fleet, Inventory, Runbook, Step, Target, load_inventory

HERE = Path(__file__).resolve().parent.parent


def target(name, domain="AD-1"):
    return Target(name, domain)


def writing_runbook(name="patch", rollback=True, approval=True):
    return Runbook(name, (Step("precheck", False), Step("apply", True)), rollback, approval)


def read_only_runbook(name="report"):
    return Runbook(name, (Step("collect", False),), True, True)


def fleet(name="prod-web", environment="PRODUCTION", credential=True, runbook="patch",
          schedule="0 2 * * 6", targets=("web-01", "web-02")):
    return Fleet(name, environment, credential, runbook, schedule, tuple(targets))


def inventory(targets=None, runbooks=None, fleets=None):
    return Inventory(
        tuple(targets or [target("web-01"), target("web-02", "AD-2")]),
        tuple(runbooks or [writing_runbook()]),
        tuple(fleets or [fleet()]),
    )


def codes(result):
    return sorted({finding.code for finding in result.findings})


class CleanTests(unittest.TestCase):
    def test_a_clean_estate_has_no_findings(self):
        result = audit(inventory())
        self.assertEqual(result.findings, ())
        self.assertEqual(result.counts, {"low": 0, "medium": 0, "high": 0})

    def test_a_clean_estate_still_lists_the_fleet(self):
        self.assertEqual([view.fleet.name for view in audit(inventory()).views], ["prod-web"])

    def test_managed_targets_counts_distinct_names(self):
        two = fleet(name="a", targets=("web-01",))
        other = fleet(name="b", targets=("web-01", "web-02"), runbook="report")
        result = audit(inventory(runbooks=[writing_runbook(), read_only_runbook()], fleets=[two, other]))
        self.assertEqual(result.managed_targets, 2)


class CoverageTests(unittest.TestCase):
    def test_a_target_in_no_fleet_is_a_high_finding(self):
        result = audit(inventory(targets=[target("web-01"), target("web-02"), target("spare-01")]))
        self.assertIn("FLT001", codes(result))
        self.assertEqual([item.subject for item in result.findings if item.code == "FLT001"], ["spare-01"])

    def test_unmanaged_targets_are_listed(self):
        result = audit(inventory(targets=[target("web-01"), target("web-02"), target("spare-01")]))
        self.assertEqual([item.name for item in result.unmanaged], ["spare-01"])

    def test_two_writing_fleets_on_one_target_is_a_high_finding(self):
        result = audit(inventory(fleets=[fleet(name="a"), fleet(name="b")]))
        self.assertIn("FLT002", codes(result))
        self.assertEqual([item.subject for item in result.findings if item.code == "FLT002"], ["web-01", "web-02"])

    def test_a_read_only_fleet_on_the_same_target_is_not_double_maintenance(self):
        result = audit(inventory(
            runbooks=[writing_runbook(), read_only_runbook()],
            fleets=[fleet(name="a"), fleet(name="b", runbook="report", schedule="0 5 * * *")],
        ))
        self.assertNotIn("FLT002", codes(result))

    def test_shared_targets_are_recorded(self):
        result = audit(inventory(fleets=[fleet(name="a"), fleet(name="b")]))
        self.assertEqual([name for name, _ in result.shared], ["web-01", "web-02"])


class FleetTests(unittest.TestCase):
    def test_a_fleet_without_a_credential_is_a_high_finding(self):
        result = audit(inventory(fleets=[fleet(credential=False)]))
        self.assertIn("FLT003", codes(result))

    def test_a_fleet_naming_an_undefined_runbook_is_a_medium_finding(self):
        result = audit(inventory(fleets=[fleet(runbook="patch-windows")]))
        self.assertIn("FLT004", codes(result))

    def test_a_production_fleet_without_a_schedule_is_a_medium_finding(self):
        result = audit(inventory(fleets=[fleet(schedule="")]))
        self.assertIn("FLT007", codes(result))

    def test_a_staging_fleet_without_a_schedule_is_fine(self):
        result = audit(inventory(fleets=[fleet(environment="STAGING", schedule="")]))
        self.assertNotIn("FLT007", codes(result))

    def test_a_fleet_in_one_domain_is_a_low_finding(self):
        result = audit(inventory(
            targets=[target("web-01", "AD-1"), target("web-02", "AD-1")],
        ))
        self.assertIn("FLT008", codes(result))

    def test_a_fleet_across_two_domains_is_fine(self):
        result = audit(inventory(targets=[target("web-01", "AD-1"), target("web-02", "AD-2")]))
        self.assertNotIn("FLT008", codes(result))

    def test_a_single_target_fleet_is_a_low_finding(self):
        result = audit(inventory(fleets=[fleet(targets=("web-01",))]))
        self.assertIn("FLT009", codes(result))

    def test_a_single_target_fleet_is_not_also_a_domain_finding(self):
        result = audit(inventory(fleets=[fleet(targets=("web-01",))]))
        self.assertNotIn("FLT008", codes(result))

    def test_an_empty_fleet_has_no_target_findings(self):
        result = audit(inventory(fleets=[fleet(targets=())]))
        self.assertNotIn("FLT008", codes(result))
        self.assertNotIn("FLT009", codes(result))

    def test_a_fleet_view_lists_its_domains(self):
        result = audit(inventory(targets=[target("web-01", "AD-1"), target("web-02", "AD-3")]))
        self.assertEqual(list(result.views[0].domains), ["AD-1", "AD-3"])

    def test_writing_fleets_are_counted(self):
        result = audit(inventory(
            runbooks=[writing_runbook(), read_only_runbook()],
            fleets=[fleet(name="a", targets=("web-01",)), fleet(name="b", runbook="report", targets=("web-02",))],
        ))
        self.assertEqual([view.fleet.name for view in result.writing_fleets], ["a"])


class RunbookTests(unittest.TestCase):
    def test_a_writing_runbook_without_a_rollback_is_a_medium_finding(self):
        result = audit(inventory(runbooks=[writing_runbook(rollback=False)]))
        self.assertIn("FLT005", codes(result))

    def test_a_writing_runbook_without_an_approval_gate_is_a_medium_finding(self):
        result = audit(inventory(runbooks=[writing_runbook(approval=False)]))
        self.assertIn("FLT006", codes(result))

    def test_a_read_only_runbook_needs_neither(self):
        read_only = Runbook("report", (Step("collect", False),), False, False)
        result = audit(inventory(runbooks=[read_only], fleets=[fleet(runbook="report")]))
        self.assertEqual(result.findings, ())

    def test_a_runbook_with_two_writing_steps_reports_the_count(self):
        result = audit(inventory(runbooks=[writing_runbook(approval=False)]))
        message = [item.message for item in result.findings if item.code == "FLT006"][0]
        self.assertIn("1 changing step", message)


class OrderingTests(unittest.TestCase):
    def test_findings_are_sorted_by_severity_then_code(self):
        result = audit(inventory(
            targets=[target("web-01"), target("web-02"), target("spare-01")],
            runbooks=[writing_runbook(rollback=False, approval=False)],
            fleets=[fleet(credential=False, schedule="")],
        ))
        order = [item.severity for item in result.findings]
        self.assertEqual(order, sorted(order, key=lambda name: {"high": 0, "medium": 1, "low": 2}[name]))

    def test_at_or_above_keeps_the_floor(self):
        result = audit(inventory(fleets=[fleet(credential=False)]))
        self.assertTrue(all(item.severity == "high" for item in result.at_or_above("high")))

    def test_counts_group_the_findings(self):
        result = audit(inventory(fleets=[fleet(credential=False)]))
        self.assertEqual(result.counts["high"], 1)

    def test_the_dictionary_carries_the_fleets(self):
        payload = audit(inventory()).as_dict()
        self.assertEqual(payload["fleets"][0]["fleet"], "prod-web")
        self.assertEqual(payload["managed_targets"], 2)
        self.assertEqual(payload["findings"], [])

    def test_the_sample_reports_the_expected_findings(self):
        result = audit(load_inventory(HERE / "samples" / "estate.json"))
        self.assertEqual(codes(result), ["FLT001", "FLT002", "FLT003", "FLT004", "FLT006", "FLT007", "FLT008", "FLT009"])
        self.assertEqual(result.counts, {"low": 3, "medium": 3, "high": 3})


if __name__ == "__main__":
    unittest.main()
