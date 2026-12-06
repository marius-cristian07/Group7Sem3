# Baseline before the refactor

Recorded on 2026-12-06 on branch `refactor` at commit `379bde8` (same code as `main` at `af5af36`, plus `.gitattributes` and these docs).

## Command

The existing Windows runner, unchanged:

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/test-all.ps1
```

It used its own Compose project (`smartoffice-tests-e335776dfb774b8b98851d421d2edf96`) on ephemeral ports, and removed only that project's containers, volumes and images afterwards. The default project (`group7sem3`) and its volume were not touched.

Environment: Windows 11, Docker Engine 29.7.2, Docker Compose v5.4.0, host Python 3.11.9 (USB tests run in `.local/usb-venv`).

## Result: all passed (exit code 0)

| Step | Result |
|---|---|
| USB bridge tests (`unittest`, host) | 8 passed |
| `alembic current` | `007 (head)` |
| `alembic check` | No new upgrade operations detected |
| Backend unit tests (`backend/tests`) | 28 passed in 0.65 s |
| Integration tests (`tests/integration`, copied into the backend container) | 37 passed in 123.40 s |
| Frontend build (`vite build`) | built |
| Frontend tests (`vitest --run`) | 13 passed (1 file) |

Total: 86 automated tests.

The previous session reported 31 integration tests. Pytest counts each parametrised case separately, which gives 37 for the same 13 test functions (`test_block_without_put` has 7 cases, `test_uncertain_write_and_review` 3, `test_group_blocks_and_overlap` 4).

## Not run

- The Playwright gates (`fleet_gate.py`, `handover_browser_gate.py`, `cleaning_browser_gate.py`) and the physical-board gates (`physical_move_gate.py`, `physical_group_gate.py`) are not part of `test-all.ps1` and were not run.
- No physical Pico and no browser flow was exercised.
