# oci-fleet-apps

Audits a Fleet Application Management estate before a maintenance run: which targets no fleet reaches, which targets two fleets both patch, which fleets cannot sign in, and which runbooks change a host with nothing to undo it.

A fleet is only as good as its coverage. A host that no fleet owns is never patched, a host that two fleets own is patched twice in one night, and a runbook with a reboot in it and no rollback is a decision nobody made. This tool reads a description of the targets, the runbooks and the fleets, and reports what a maintenance run would actually do. It does not call the Fleet Application Management API.

## What it reports

```
$ python -m fleet.cli samples/estate.json --fail-on high
5 fleet(s), 7 managed target(s), 4 fleet(s) that write

  prod-web       PRODUCTION      2 target(s) in AD-1
                 runbook patch-linux, 0 2 * * 6
  prod-app       PRODUCTION      2 target(s) in AD-1, AD-2
                 runbook patch-linux, no schedule
  prod-db        PRODUCTION      1 target(s) in AD-1
                 runbook db-patch, 0 3 * * 0
  batch          NON_PRODUCTION  2 target(s) in AD-1, AD-2
                 runbook patch-linux, 0 1 * * *
  sandbox        STAGING         1 target(s) in AD-2
                 runbook patch-windows (not defined), 30 4 * * *

unmanaged targets: spare-01

9 finding(s):
  high   FLT001  spare-01: is in the target inventory but in no fleet, so no runbook will ever reach it
  high   FLT002  app-01: is maintained by prod-app, batch, so two runbooks write to it and the second one patches a host the first is still rebooting
  high   FLT003  prod-db: has no credential, so every task against its targets fails at sign-in
  medium FLT004  sandbox: runs patch-windows, which is not in the runbook list, so nobody can read what it does
  medium FLT006  patch-linux: runs 2 changing step(s) without an approval gate
  medium FLT007  prod-app: is a production fleet with no schedule, so its maintenance only happens when someone remembers
  low    FLT008  prod-web: holds all 2 target(s) in AD-1, so one domain outage stops the service
  low    FLT009  prod-db: holds a single target (db-01), which is a schedule entry rather than a fleet
  low    FLT009  sandbox: holds a single target (web-03), which is a schedule entry rather than a fleet
```

Exit codes: `0` nothing at or above `--fail-on`, `2` something is, `1` the inventory could not be read.

## Rules

| Code | Severity | What it catches |
| --- | --- | --- |
| FLT001 | high | A target in the inventory that no fleet holds, so no runbook reaches it |
| FLT002 | high | A target two writing fleets hold, so it is maintained twice |
| FLT003 | high | A fleet with no credential, so every task fails at sign-in |
| FLT004 | medium | A fleet naming a runbook that is not defined |
| FLT005 | medium | A runbook with a changing step and no rollback workflow |
| FLT006 | medium | A runbook with a changing step and no approval gate |
| FLT007 | medium | A production fleet with no schedule |
| FLT008 | low | A fleet whose targets all sit in one availability domain |
| FLT009 | low | A fleet holding a single target |

A fleet whose runbook only reads counts as coverage for FLT001 and does not count as double maintenance for FLT002, because two reports running against one host is not two patches.

## The input

```json
{
  "targets": [
    {"name": "web-01", "availability_domain": "AD-1"},
    {"name": "web-02", "availability_domain": "AD-2"}
  ],
  "runbooks": [
    {
      "name": "patch-linux",
      "rollback": true,
      "approval_required": false,
      "steps": [
        {"name": "precheck", "destructive": false},
        {"name": "patch", "destructive": true},
        {"name": "reboot", "destructive": true}
      ]
    }
  ],
  "fleets": [
    {
      "name": "prod-web",
      "environment": "PRODUCTION",
      "credential": true,
      "runbook": "patch-linux",
      "schedule": "0 2 * * 6",
      "targets": ["web-01", "web-02"]
    }
  ]
}
```

`--json` prints the whole result as JSON. A fleet that names a target the inventory does not list, a duplicate name anywhere, a schedule that is not five cron fields, an environment outside PRODUCTION, NON_PRODUCTION and STAGING, a runbook with no steps or two steps of the same name, and a flag that is not true or false all stop the run: those are mistakes in the inventory, not findings about an estate.

## Terraform

`terraform/` creates the fleet, its vault-backed credential, the patch policy property and a recurring maintenance window, which are the four things the audit expects to find on a production fleet.

```
cd terraform
terraform init -backend=false
terraform validate
terraform test
```

`terraform test` runs nine cases against a mocked provider: two plans (a production fleet with a recurring window, and a staging fleet with a four-hour window flagged as an outage) and seven refusals (a fleet name with capitals, an environment of DEV, a credential that is not a vault secret, a property id that is not an OCID, a duration written in words, a window start with no timezone, and a recurrence of four fields).

## Deployment status

**Not deployed.** Nothing in `terraform/` has been applied to a tenancy. CI plans against a mocked provider only, so there are no credentials and no OCI account involved. The estate in `samples/` is fictional, and no fleet, credential or window described here exists in any tenancy.

## Limits

- The audit reads the inventory, not the service. A target that the inventory says a fleet holds may have been removed from that fleet in the console, and this tool cannot see it.
- Availability domains come from the inventory as strings. The tool does not know which region those domains are in or whether the fleet spans fault domains inside them.
- A runbook is judged by its flags and the destructive marks on its steps. A step marked read-only that reboots a host is still invisible here.
- Ordering and dependencies between fleets are out of scope: two fleets patching the same host on the same night is reported, two fleets patching different hosts that serve one application is not.
- Schedule conflicts are not detected. Two fleets with the same cron expression on overlapping targets show up as FLT002, not as a timing collision.
