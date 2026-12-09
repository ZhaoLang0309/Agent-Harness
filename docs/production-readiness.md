# Production readiness

The first production target is an internal pilot on a managed Apple Silicon
Mac with one trusted employee account and an explicit workspace. The desktop
app starts a loopback Python service as the logged-in user. The same runtime
supports local CLI and browser clients. A shared or remote enterprise service
requires separate identity, isolation and operational acceptance.

## Data and execution boundaries

| Area | Current behavior | Pilot expectation |
| --- | --- | --- |
| Credentials | Existing environment or workspace credentials take precedence. The model setup screen can save an API key in a user-only local file. | Use pilot-approved provider credentials. Move desktop-managed credentials to the macOS Keychain and verify migration, rotation and deletion. |
| Model data | The configured provider can receive prompts, relevant session context, tool observations and selected knowledge passages. Document import and indexing run locally. | Define approved knowledge and workspace data classes before sending a live request. Use synthetic data for release checks. |
| Tools | Tools use the logged-in account's permissions. The UI asks before running a tool. | Limit the pilot workspace and tool set. Verify denial, cancellation and restart with representative tasks. Treat shell approval as authorization to execute with the user's OS privileges. |
| State | Completed history, knowledge indexes and preferences are local. Quitting stops the desktop-owned service. | Test upgrade and rollback with an isolated copy of state, then test recovery from an interrupted run. |
| Business integration | The example service flows use simulated records and policy fixtures. | Validate the chosen business backend's authentication, authorization and source-of-truth behavior independently before enabling live reads or writes. |

## Delivery order

1. **Open-source release.** Approve a license for the source, review historical
   commit metadata and redistribute only cleared assets. Keep the Linux offline
   and source/wheel checks. Compile the release and debug desktop code in macOS
   CI on public changes or on a manually dispatched private run.
2. **Install and recover.** Sign and notarize the desktop package. Check a
   clean install, upgrade with existing data, and rollback on a clean supported
   Mac. Record the tested build, OS and artifact digest.
3. **Harden and pilot.** Verify credential storage and rotation, tool policy,
   redacted diagnostics, and state recovery. Run a bounded pilot with explicit
   checks for startup, citations, permission denial and cancellation. Record
   errors and latency using logs that exclude sensitive inputs and credentials.
4. **Expand deployment.** Choose the next business integration or multi-user
   requirement using pilot evidence. Confirm tenancy, authentication, audit and
   workload limits before offering a shared service.
