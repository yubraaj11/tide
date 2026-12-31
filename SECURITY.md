# Security policy

## Supported versions

tide-jobs is pre-1.0. Only the latest released version receives security fixes.

## Reporting a vulnerability

**Please don't open a public issue.** Report it privately through GitHub: go to *Security → Report a vulnerability* on <https://github.com/yubraaj11/tide-jobs>.

Include the affected version, a description, and steps to reproduce. You can expect an acknowledgement within 7 days. Once a fix is released, we'll credit you in the changelog unless you'd rather we didn't.

## Deployment security notes

Some properties of tide-jobs's design matter for how you deploy it. They are documented, not bugs:

- **Redis is a trusted component.** streaQ serializes job arguments and results with `pickle`, so anyone who can write to the queue's Redis can run code on your workers. Keep Redis private, require authentication (a password or ACL), and use TLS (`rediss://`) across untrusted networks.
- **The monitoring router and dashboard have no built-in authentication.** Job results and error messages may contain sensitive data. Mount them behind your own auth or an internal-only ingress. See [Monitoring](https://yubraaj11.github.io/tide-jobs/monitoring/#securing-it).
