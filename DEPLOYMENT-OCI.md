# OCI deployment preparation — Hyderabad

This is a deployment checklist, not an instruction to provision resources.

## Pre-flight checks
- Confirm Hyderabad region subscription (`ap-hyderabad-1`) in the tenancy.
- Confirm current Always Free eligibility, service limits, shape availability and capacity in the OCI Console.
- Review the live OCI price list for Compute, Block Volume, Object Storage, networking, load balancing, logging and outbound transfer.
- Estimate usage and set budgets / cost alerts where available.
- Get explicit approval before creating any resource that could incur charges.

## Recommended security boundaries
- VCN with segmented subnets.
- Public ingress only through a hardened HTTPS entry point.
- Private application subnet for compute where feasible.
- Network Security Groups with least-privilege rules.
- No public SSH; prefer OCI Bastion or an approved secure administration path.
- Object Storage bucket private by default; grant only the application identity access to the required bucket and object operations.
- Use OCI instance/resource principals where supported; do not store OCI API private keys in the repository.
- Store `SECRET_KEY`, database credentials and other secrets in a managed secret store or protected environment configuration.
- Disable debug mode; use Gunicorn behind a supported reverse proxy / load balancer.
- Enable HTTPS, secure cookies, HSTS after HTTPS is correctly configured, and security patching.
- Centralize logs, monitor health, configure alerts and test restore procedures.

## Application changes before production
- Replace SQLite with a supported production database for multi-user concurrency.
- Move media to OCI Object Storage using a storage adapter and private object access.
- Add background processing for large video files and thumbnails if required.
- Configure database backups and object versioning / lifecycle policies.
- Validate upload size, file type, antivirus scanning and retention requirements.
- Run the test suite and a deployment smoke test.


## Hyderabad / Always Free facts to verify

- Hyderabad is `ap-hyderabad-1` and currently has one availability domain. This reduces in-region availability-domain redundancy options; plan backups and recovery accordingly.
- Oracle's Always Free compute allowances are tied to the tenancy's home region. Confirm Hyderabad is the tenancy home region before assuming an Always Free VM can be created there.
- Always Free capacity is not guaranteed at the moment you create a VM. An out-of-host-capacity response is possible.
- Re-check service eligibility, shape availability, quotas and prices in the live OCI Console immediately before provisioning. This package makes no claim that a particular shape, Object Storage tier, load balancer or database is free in your tenancy.
