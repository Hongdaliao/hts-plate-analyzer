# Security policy

## Supported versions

Security fixes are accepted for the current public release line, currently
**4.3.x**.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through this repository's
GitHub **Security → Report a vulnerability / Security Advisories** interface
once the repository is public. Do not include confidential data in a report;
use a minimal synthetic proof of concept. Maintainers will acknowledge the
report, investigate, and coordinate disclosure.

## Threat model and local-expression caveat

HTS Plate Analyzer is an offline desktop application for trusted local files.
It does not run a web service, accept network requests, or execute uploaded
code automatically. The principal inputs are laboratory plate files and
compound libraries.

**Custom formula columns and custom hit rules are evaluated as expressions.**
The implementation removes builtins and exposes data and selected library
objects, but Python `eval`, NumPy objects, and pandas expression evaluation
must not be treated as a hardened sandbox. A crafted expression could abuse
object introspection or consume resources. Therefore:

- only enter expressions you wrote or reviewed;
- do not load saved sessions, report inputs, or expressions from untrusted
  parties;
- treat expression hardening as a code-quality backlog item, not as a
  guarantee.

Reports are HTML/JavaScript artifacts opened locally. Treat a report received
from an untrusted source like any other active document and open it in a
current browser with appropriate isolation.

Vulnerability reports about expression sandbox escape are still welcome, but
the project will document the trust boundary honestly rather than claim
sandbox-grade isolation.
