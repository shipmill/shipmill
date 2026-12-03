### Added

- Spec 087's sandbox probe records ssh, Docker's socket and a Linux gate's local port (S-087-29): ssh opens to an allowed domain's port 22 through the `ProxyCommand` the sandbox's `GIT_SSH_COMMAND` carries, with any key the session may read; `allowUnixSockets` (macOS) and `allowAllUnixSockets` (Linux) open the whole Docker API; on Linux `"127.0.0.1:<port>"` in `allowedDomains` opens that port only through the proxy, and `allowLocalBinding` opens none (Claude Code 2.1.330 on macOS, 2.1.335 on Linux) (#1652)
