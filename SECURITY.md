# Security Policy

## Supported versions

Only the latest release of LOOMO ERP Community Edition receives security fixes.

| Version | Supported |
|---|---|
| Latest release | Yes |
| Older releases | No |

Vulnerabilities in upstream Frappe Framework, ERPNext or Frappe HR should also be reported to
Frappe: https://frappe.io/security

## Reporting a vulnerability

**Please do not report security vulnerabilities through public GitHub issues, discussions or pull requests.**

Report privately through GitHub: open the **Security** tab of this repository and click
**Report a vulnerability**.

If you cannot use GitHub, email **security@loomo.biz**.

Please include:

- The affected version or commit
- The steps to reproduce, or a proof of concept
- The impact you expect (for example data exposure or privilege escalation)
- Any suggested fix or mitigation

## What to expect

- We acknowledge your report within **5 business days**.
- We send an initial assessment within **10 business days**.
- We keep you informed until the issue is fixed and tell you when the advisory is published.
- We credit you in the advisory unless you ask us not to.

Please give us a reasonable time to release a fix before you disclose the issue publicly.

## Scope

In scope: the code in this repository and the installation setups it documents (Bench and Docker
Compose).

Out of scope: LOOMO's hosted SaaS services, third-party infrastructure, social engineering, and
denial-of-service testing.

## Secure deployment reminders

This repository ships no credentials. Before you run LOOMO ERP in production:

- Set your own database root password, Administrator password and `encryption_key` (see the
  installation guide).
- Generate your own TLS certificates and private keys. Never reuse sample values.
- Keep the stack updated with the latest release.
