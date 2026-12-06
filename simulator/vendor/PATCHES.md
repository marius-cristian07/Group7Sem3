# Local changes to the vendored WiFi2BLE simulator

The teacher's simulator (MIT, Krzysztof Sierszecki, SDU, 2024) is vendored in this directory. SmartOffice changes two files, `simulator/main.py` and `simulator/simple_rest_server.py`. Each change is marked with a `# SmartOffice:` comment. Every other vendored file is unchanged. That covers `desk.py`, `desk_manager.py`, `users.py`, `LICENSE`, `README.md`, `docs/openapi.json` and `data/desks_state.json`.

The original source archive is not kept in this repository. Its SHA-256 is recorded in the README section "Teacher import and local diff". Removed lines are therefore described here, not shown as a diff.

## simulator/simple_rest_server.py — credential-safe request logging

Marker: `# SmartOffice: the raw request line contains a credential. Log only safe fields.`

**Why.** The API key is part of the request path (`/api/v2/<key>/desks/...`). Logging the path, the raw request line or a response body would write the credential, and desk data, to the container log.

**What changed.**

- Every logger call that printed `self.path`, the API key or the response body was removed. That was about 20 lines across `do_GET`, `do_PUT`, the 405 method handlers (`do_POST`, `do_DELETE`, `do_PATCH`) and `_is_valid_path`. Request handling, routes, status codes and response payloads are unchanged.
- `handle_one_request` is overridden. It records a start time and resets `path_parts` for each request, then calls the base implementation.
- `log_request` is overridden. It now writes the only per-request log line: `method=<GET|PUT|DELETE|POST|PATCH|OTHER> desk=<desk ID or -> status=<code> elapsed_ms=<ms>`. The desk ID is logged only when it has the expected `xx:xx:xx:xx:xx:xx` form.
- `log_message` is overridden to do nothing. The standard `BaseHTTPRequestHandler` access and error messages can echo the raw request text.

The vendor's startup, movement and persistence diagnostics are kept.

## simulator/main.py — `--host` option

Marker: `# SmartOffice: containers select their bind address explicitly.`

**Why.** Inside a container the server must listen on `0.0.0.0` to be reachable over the Compose network. Upstream it always binds `localhost`.

**What changed.** This is the only other difference from upstream:

- `run()` takes a `host` parameter, default `"localhost"`, and binds `server_address = (host, port)`.
- The CLI adds `--host`, default `localhost`, and passes `args.host` to `run()`.

Without `--host` the behaviour matches upstream. `simulator/Dockerfile` passes `--host 0.0.0.0`.

## Packaging

`simulator/.dockerignore` admits only the runtime modules, `LICENSE` and the fixture into the image. This file is therefore not part of the simulator image.
