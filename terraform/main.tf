terraform {
  required_version = ">= 1.9.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = ">= 6.0.0"
    }
  }
}

provider "oci" {
  tenancy_ocid = var.tenancy_ocid
  region       = var.region
}

variable "tenancy_ocid" {
  description = "Tenancy OCID. Only needed for a real plan or apply."
  type        = string

  validation {
    condition     = startswith(var.tenancy_ocid, "ocid1.tenancy.")
    error_message = "the tenancy OCID must start with ocid1.tenancy."
  }
}

variable "region" {
  description = "Region identifier, for example ap-mumbai-1."
  type        = string
}

variable "compartment_id" {
  description = "Compartment the fleet, its credential and its window live in."
  type        = string

  validation {
    condition     = startswith(var.compartment_id, "ocid1.")
    error_message = "the compartment id must look like an OCID."
  }
}

variable "fleet_name" {
  description = "Display name of the fleet."
  type        = string
  default     = "prod-web"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,40}$", var.fleet_name))
    error_message = "the fleet name is lower case letters, digits and dashes."
  }
}

variable "environment_type" {
  description = "PRODUCTION, NON_PRODUCTION or STAGING."
  type        = string
  default     = "PRODUCTION"

  validation {
    condition     = contains(["PRODUCTION", "NON_PRODUCTION", "STAGING"], var.environment_type)
    error_message = "the environment is one of PRODUCTION, NON_PRODUCTION or STAGING."
  }
}

variable "credential_secret_id" {
  description = "Vault secret holding the SSH credential the fleet signs in with."
  type        = string

  validation {
    condition     = startswith(var.credential_secret_id, "ocid1.vaultsecret.")
    error_message = "the credential is a vault secret OCID."
  }
}

variable "patch_property_id" {
  description = "Fleet property that carries the patch policy id."
  type        = string

  validation {
    condition     = startswith(var.patch_property_id, "ocid1.")
    error_message = "the property id must look like an OCID."
  }
}

variable "patch_policy_value" {
  description = "Value the fleet property is set to."
  type        = string
  default     = "monthly-security"
}

variable "window_duration" {
  description = "How long the maintenance window runs, as an ISO 8601 duration."
  type        = string
  default     = "PT2H"

  validation {
    condition     = can(regex("^PT[1-9][0-9]?H$", var.window_duration))
    error_message = "the window duration is PT<n>H, between one and ninety-nine hours."
  }
}

variable "window_start" {
  description = "When the first window opens, as an RFC 3339 timestamp."
  type        = string
  default     = "2026-12-30T02:00:00Z"

  validation {
    condition     = can(regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", var.window_start))
    error_message = "the window start is an RFC 3339 timestamp in UTC."
  }
}

variable "recurrences" {
  description = "Five cron fields describing the repeat."
  type        = string
  default     = "0 2 * * 6"

  validation {
    condition     = length(split(" ", var.recurrences)) == 5
    error_message = "the recurrence is five cron fields."
  }
}

variable "is_outage" {
  description = "Whether the window is expected to interrupt service."
  type        = bool
  default     = false
}

resource "oci_fleet_apps_management_fleet" "this" {
  compartment_id   = var.compartment_id
  display_name     = var.fleet_name
  environment_type = var.environment_type
  description      = "Maintained by the fleet audit run"

  details {
    fleet_type = "GENERIC"
  }

  resource_selection {
    resource_selection_type = "MANUAL"
  }

  freeform_tags = {
    managed_by = "fleet-apps-audit"
  }
}

# Without a credential every task against a target fails at sign-in, which is
# the finding FLT003 reports; the plan creates the one the audit expects.
resource "oci_fleet_apps_management_fleet_credential" "this" {
  compartment_id = var.compartment_id
  display_name   = "${var.fleet_name}-ssh"
  fleet_id       = oci_fleet_apps_management_fleet.this.id

  entity_specifics {
    credential_level = "FLEET"
  }

  user {
    credential_type = "VAULT_SECRET"
    secret_id       = var.credential_secret_id
  }

  password {
    credential_type = "VAULT_SECRET"
    secret_id       = var.credential_secret_id
  }
}

resource "oci_fleet_apps_management_fleet_property" "patch_policy" {
  compartment_id = var.compartment_id
  fleet_id       = oci_fleet_apps_management_fleet.this.id
  property_id    = var.patch_property_id
  value          = var.patch_policy_value
}

# The schedule the audit looks for on a production fleet. A fleet with no
# window is the FLT007 finding, so the plan always creates one.
resource "oci_fleet_apps_management_maintenance_window" "patch" {
  compartment_id      = var.compartment_id
  display_name        = "${var.fleet_name}-patch"
  duration            = var.window_duration
  time_schedule_start = var.window_start
  is_recurring        = true
  recurrences         = var.recurrences
  is_outage           = var.is_outage

  freeform_tags = {
    managed_by = "fleet-apps-audit"
  }
}

output "fleet_id" {
  description = "OCID of the fleet."
  value       = oci_fleet_apps_management_fleet.this.id
}

output "fleet_name" {
  description = "Display name in force."
  value       = oci_fleet_apps_management_fleet.this.display_name
}

output "environment_type" {
  description = "Environment the fleet is declared as."
  value       = oci_fleet_apps_management_fleet.this.environment_type
}

output "window_is_recurring" {
  description = "Whether the maintenance window repeats."
  value       = oci_fleet_apps_management_maintenance_window.patch.is_recurring
}

output "credential_id" {
  description = "OCID of the fleet credential."
  value       = oci_fleet_apps_management_fleet_credential.this.id
}
