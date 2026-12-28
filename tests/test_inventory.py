import json
import tempfile
import unittest
from pathlib import Path

from fleet.inventory import ENVIRONMENTS, Fleet, Inventory, InventoryError, Runbook, Step, load_inventory

HERE = Path(__file__).resolve().parent.parent


def write(payload):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(payload, handle)
    handle.close()
    return handle.name


def base():
    return {
        "targets": [
            {"name": "web-01", "availability_domain": "AD-1"},
            {"name": "web-02", "availability_domain": "AD-2"},
        ],
        "runbooks": [
            {
                "name": "patch-linux",
                "rollback": True,
                "approval_required": True,
                "steps": [
                    {"name": "precheck", "destructive": False},
                    {"name": "patch", "destructive": True},
                ],
            }
        ],
        "fleets": [
            {
                "name": "prod-web",
                "environment": "PRODUCTION",
                "credential": True,
                "runbook": "patch-linux",
                "schedule": "0 2 * * 6",
                "targets": ["web-01", "web-02"],
            }
        ],
    }


class SampleTests(unittest.TestCase):
    def test_reads_the_sample(self):
        inventory = load_inventory(HERE / "samples" / "estate.json")
        self.assertEqual(len(inventory.targets), 8)
        self.assertEqual(len(inventory.runbooks), 2)
        self.assertEqual(len(inventory.fleets), 5)

    def test_the_sample_has_an_undefined_runbook(self):
        inventory = load_inventory(HERE / "samples" / "estate.json")
        self.assertIsNone(inventory.runbook("patch-windows"))

    def test_target_lookup_returns_none_for_an_unknown_name(self):
        inventory = load_inventory(HERE / "samples" / "estate.json")
        self.assertIsNone(inventory.target("ghost-01"))

    def test_the_sample_defaults_are_read(self):
        inventory = load_inventory(write({
            "targets": [{"name": "a"}],
            "runbooks": [{"name": "r", "steps": [{"name": "s"}]}],
            "fleets": [{"name": "f", "environment": "staging", "runbook": "r"}],
        }))
        self.assertEqual(inventory.targets[0].availability_domain, "AD-1")
        self.assertFalse(inventory.runbooks[0].rollback)
        self.assertFalse(inventory.runbooks[0].steps[0].destructive)
        self.assertEqual(inventory.fleets[0].schedule, "")
        self.assertEqual(inventory.fleets[0].targets, ())
        self.assertEqual(inventory.fleets[0].environment, "STAGING")


class DerivedTests(unittest.TestCase):
    def test_destructive_steps_are_filtered(self):
        runbook = Runbook("r", (Step("a", False), Step("b", True), Step("c", True)), True, True)
        self.assertEqual([step.name for step in runbook.destructive_steps], ["b", "c"])

    def test_a_runbook_with_a_destructive_step_writes(self):
        self.assertTrue(Runbook("r", (Step("b", True),), True, True).writes)

    def test_a_runbook_of_reads_does_not_write(self):
        self.assertFalse(Runbook("r", (Step("a", False),), True, True).writes)

    def test_environments_are_the_three_the_service_uses(self):
        self.assertEqual(ENVIRONMENTS, ("PRODUCTION", "NON_PRODUCTION", "STAGING"))

    def test_the_inventory_is_made_of_records(self):
        inventory = load_inventory(write(base()))
        self.assertIsInstance(inventory, Inventory)
        self.assertIsInstance(inventory.fleets[0], Fleet)


class RefusalTests(unittest.TestCase):
    def assert_refused(self, payload, fragment):
        with self.assertRaises(InventoryError) as caught:
            load_inventory(write(payload))
        self.assertIn(fragment, str(caught.exception))

    def test_a_missing_targets_key_is_refused(self):
        payload = base()
        del payload["targets"]
        self.assert_refused(payload, "targets")

    def test_a_missing_runbooks_key_is_refused(self):
        payload = base()
        del payload["runbooks"]
        self.assert_refused(payload, "runbooks")

    def test_a_missing_fleets_key_is_refused(self):
        payload = base()
        del payload["fleets"]
        self.assert_refused(payload, "fleets")

    def test_an_empty_fleet_list_is_refused(self):
        payload = base()
        payload["fleets"] = []
        self.assert_refused(payload, "non-empty fleets")

    def test_an_empty_target_list_is_refused(self):
        payload = base()
        payload["targets"] = []
        self.assert_refused(payload, "non-empty targets")

    def test_a_duplicate_target_is_refused(self):
        payload = base()
        payload["targets"].append({"name": "web-01"})
        self.assert_refused(payload, "appears twice")

    def test_a_duplicate_runbook_is_refused(self):
        payload = base()
        payload["runbooks"].append(dict(payload["runbooks"][0]))
        self.assert_refused(payload, "appears twice")

    def test_a_duplicate_fleet_is_refused(self):
        payload = base()
        payload["fleets"].append(dict(payload["fleets"][0]))
        self.assert_refused(payload, "appears twice")

    def test_an_unknown_environment_is_refused(self):
        payload = base()
        payload["fleets"][0]["environment"] = "DEV"
        self.assert_refused(payload, "environment must be one of")

    def test_a_fleet_naming_an_unknown_target_is_refused(self):
        payload = base()
        payload["fleets"][0]["targets"] = ["web-01", "ghost-01"]
        self.assert_refused(payload, "not in the target inventory")

    def test_a_fleet_listing_a_target_twice_is_refused(self):
        payload = base()
        payload["fleets"][0]["targets"] = ["web-01", "web-01"]
        self.assert_refused(payload, "twice")

    def test_a_schedule_of_four_fields_is_refused(self):
        payload = base()
        payload["fleets"][0]["schedule"] = "0 2 * *"
        self.assert_refused(payload, "five cron fields")

    def test_an_empty_runbook_is_refused(self):
        payload = base()
        payload["runbooks"][0]["steps"] = []
        self.assert_refused(payload, "non-empty steps")

    def test_two_steps_with_one_name_are_refused(self):
        payload = base()
        payload["runbooks"][0]["steps"].append({"name": "patch", "destructive": False})
        self.assert_refused(payload, "same name")

    def test_a_text_flag_is_refused(self):
        payload = base()
        payload["runbooks"][0]["rollback"] = "yes"
        self.assert_refused(payload, "true or false")

    def test_a_blank_name_is_refused(self):
        payload = base()
        payload["targets"][0]["name"] = "  "
        self.assert_refused(payload, "non-empty string")

    def test_a_target_that_is_not_an_object_is_refused(self):
        payload = base()
        payload["targets"] = ["web-01"]
        self.assert_refused(payload, "must be a JSON object")

    def test_a_step_that_is_not_an_object_is_refused(self):
        payload = base()
        payload["runbooks"][0]["steps"] = ["patch"]
        self.assert_refused(payload, "must be a JSON object")

    def test_a_top_level_list_is_refused(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write("[]")
        handle.close()
        with self.assertRaises(InventoryError):
            load_inventory(handle.name)

    def test_invalid_json_is_refused(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write("{not json")
        handle.close()
        with self.assertRaises(InventoryError):
            load_inventory(handle.name)

    def test_a_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            load_inventory("/tmp/definitely-not-here-estate.json")


if __name__ == "__main__":
    unittest.main()
