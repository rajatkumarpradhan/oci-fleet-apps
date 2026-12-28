# The provider is mocked, so the plan runs without credentials or a tenancy.
mock_provider "oci" {}

variables {
  tenancy_ocid         = "ocid1.tenancy.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  region               = "ap-mumbai-1"
  compartment_id       = "ocid1.compartment.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  credential_secret_id = "ocid1.vaultsecret.oc1.ap-mumbai-1.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  patch_property_id    = "ocid1.fleetproperty.oc1.ap-mumbai-1.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}

run "plans_a_production_fleet_with_a_window" {
  command = plan

  assert {
    condition     = output.fleet_name == "prod-web"
    error_message = "the fleet keeps the default name."
  }

  assert {
    condition     = output.environment_type == "PRODUCTION"
    error_message = "the default environment is production."
  }

  assert {
    condition     = output.window_is_recurring == true
    error_message = "the maintenance window repeats."
  }
}

run "a_staging_fleet_keeps_its_environment" {
  command = plan

  variables {
    environment_type = "STAGING"
    window_duration  = "PT4H"
    is_outage        = true
  }

  assert {
    condition     = output.environment_type == "STAGING"
    error_message = "the environment is carried through."
  }

  assert {
    condition     = oci_fleet_apps_management_maintenance_window.patch.duration == "PT4H"
    error_message = "the window duration is the one asked for."
  }
}

run "a_fleet_name_with_capitals_is_refused" {
  command = plan

  variables {
    fleet_name = "Prod-Web"
  }

  expect_failures = [var.fleet_name]
}

run "an_environment_outside_the_three_is_refused" {
  command = plan

  variables {
    environment_type = "DEV"
  }

  expect_failures = [var.environment_type]
}

run "a_credential_that_is_not_a_vault_secret_is_refused" {
  command = plan

  variables {
    credential_secret_id = "ocid1.compartment.oc1..aaaaaaaa"
  }

  expect_failures = [var.credential_secret_id]
}

run "a_property_id_that_is_not_an_ocid_is_refused" {
  command = plan

  variables {
    patch_property_id = "patch-policy"
  }

  expect_failures = [var.patch_property_id]
}

run "a_window_duration_in_words_is_refused" {
  command = plan

  variables {
    window_duration = "two hours"
  }

  expect_failures = [var.window_duration]
}

run "a_window_start_without_a_timezone_is_refused" {
  command = plan

  variables {
    window_start = "2026-12-30 02:00"
  }

  expect_failures = [var.window_start]
}

run "a_recurrence_of_four_fields_is_refused" {
  command = plan

  variables {
    recurrences = "0 2 * *"
  }

  expect_failures = [var.recurrences]
}
