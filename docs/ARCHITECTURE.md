# Architecture

## Components

```mermaid
flowchart LR
    browser[Dashboard<br/>React, Vite] -- /api, cookie + CSRF --> backend
    backend[Backend<br/>FastAPI, one worker] -- SQL --> db[(PostgreSQL)]
    backend -- HTTP, API key --> sim[WiFi2BLE simulator<br/>7 desks]
    mock[mock-pico<br/>profile mock] -- /api/pico, bearer token --> backend
    bridge[tools/usb_bridge.py<br/>physical mode] -- /api/pico, bearer token --> backend
    pico[PicoBricks Pico W] -- USB serial frames --> bridge
```

The backend runs three loops in one process: the **monitor** polls the simulator every second and stores
each desk's latest reading and safety timestamps; **desk control** advances every movement command; the
**scheduler** starts cleaning windows and their returns. All three, and every request that changes a command,
take the same PostgreSQL advisory lock, so they never interleave.

Whether the Pico and each dashboard are connected is kept **in memory** (`services/presence.py`), as leases
renewed by heartbeats every 2 seconds and valid for 6. After a restart nothing is connected until the next
heartbeat, so a move waiting for its countdown is blocked rather than sent. This is why the backend runs a
single worker.

The shared Pico's ID and token come from the environment (`PICO_DEVICE_ID`, `PICO_TOKEN`); there is no device
table.

## A move, step by step

1. A request (an employee for the claimed desk, or a manager for a group or a cleaning window) creates a
   `desk_commands` row in state `warning` and a `notifications` row. One active command per desk, and a
   repeated `client_request_id` returns the same command.
2. The Pico and the dashboard each confirm the warning. When both have, within 30 seconds, the command moves
   to `countdown` with `cancel_until` 10 seconds after the later receipt. Either side can cancel until then.
3. When the countdown ends and every check still holds (same operator and claim, fresh readings, no fault, Pico
   and dashboard still connected), the command is reserved for sending (`dispatch_reserved`). That single
   conditional update is the only permission to send.
4. The target is sent to the simulator. Then `moving` until a reading taken after the simulator accepted the
   target shows the desk stopped there (`completed`), or a fault (`failed`), or a gap or the 35-second timeout
   (`uncertain`). A manager can mark an uncertain command reviewed once two readings show the desk stopped.

The allowed state changes are the `TRANSITIONS` table in `services/desk_control.py`.

## Database

11 tables, 113 columns, one Alembic migration (`001_initial`). Reading history is not stored: each desk row
keeps four timestamps (`last_activity_at`, `last_fault_at`, `last_gap_at`, `last_lost_at`) that answer the
safety questions a history used to. `docs/refactor/CHANGES.md` lists each old table and what replaced it.

```mermaid
erDiagram
    desks {
        text id PK
        text name
        int x
        int y
        int min_mm
        int max_mm
        int height_mm
        int speed_mm_s
        text source_status
        bool position_lost
        bool overload_up
        bool overload_down
        bool anti_collision
        int activations
        int sit_stand_count
        int generation
        text continuity
        timestamptz last_seen_at
        timestamptz read_started_at
        timestamptz prior_stationary_at
        timestamptz last_activity_at
        timestamptz last_fault_at
        timestamptz last_gap_at
        timestamptz last_lost_at
    }
    users {
        uuid id PK
        text email
        text password_hash
        text role
        int sit_mm
        int stand_mm
        int sit_limit_min
    }
    desk_claims {
        uuid id PK
        uuid user_id FK
        text desk_id FK
        timestamptz claimed_at
        timestamptz interpretation_started_at
        timestamptz released_at
    }
    desk_errors {
        text desk_id PK,FK
        int generation PK
        int source_time_s PK
        int error_code PK
        timestamptz first_observed_at
    }
    login_sessions {
        uuid id PK
        uuid user_id FK
        timestamptz expires_at
        bool is_operator
    }
    schedules {
        uuid id PK
        uuid creator_id FK
        int_array weekdays
        text start_local
        text end_local
        int raise_mm
        int return_mm
        bool active
        timestamptz next_start_at
    }
    cleaning_runs {
        uuid id PK
        uuid schedule_id FK
        uuid actor_id FK
        uuid request_id
        timestamptz scheduled_at
        timestamptz start_at
        timestamptz return_at
        int raise_mm
        int return_mm
        text reason
        bool return_pending
    }
    sitting_episodes {
        uuid id PK
        uuid claim_id FK
        timestamptz started_at
        timestamptz last_valid_at
        timestamptz ended_at
        text end_reason
    }
    desk_commands {
        uuid id PK
        uuid actor_id FK
        uuid session_id
        uuid client_request_id
        text desk_id FK
        uuid claim_id FK
        uuid run_id FK
        text leg
        text source
        int target_mm
        int generation
        text state
        text reason
        timestamptz created_at
        timestamptz updated_at
        timestamptz warned_at
        timestamptz cancel_until
        timestamptz reserved_at
        timestamptz accepted_at
        int accepted_mm
        timestamptz settled_at
        uuid reviewer_id FK
        text review_note
    }
    command_history {
        bigint id PK
        uuid command_id FK
        text state
        timestamptz at
        text reason
    }
    notifications {
        uuid id PK
        text kind
        uuid command_id FK
        uuid run_id FK
        text leg
        uuid episode_id FK
        int seq
        timestamptz created_at
        timestamptz expires_at
        timestamptz pico_delivered_at
        timestamptz dashboard_delivered_at
        text response
        timestamptz response_at
    }
    desks ||--o{ desk_claims : "desk_id"
    users ||--o{ desk_claims : "user_id"
    desks ||--o{ desk_errors : "desk_id"
    users ||--o{ login_sessions : "user_id"
    users ||--o{ schedules : "creator_id"
    users ||--o{ cleaning_runs : "actor_id"
    schedules o|--o{ cleaning_runs : "schedule_id"
    desk_claims ||--o{ sitting_episodes : "claim_id"
    users ||--o{ desk_commands : "actor_id"
    desk_claims o|--o{ desk_commands : "claim_id"
    desks ||--o{ desk_commands : "desk_id"
    users o|--o{ desk_commands : "reviewer_id"
    cleaning_runs o|--o{ desk_commands : "run_id"
    desk_commands ||--o{ command_history : "command_id"
    desk_commands o|--o{ notifications : "command_id"
    sitting_episodes o|--o{ notifications : "episode_id"
    cleaning_runs o|--o{ notifications : "run_id"
```

`desk_commands.session_id` is the operator's login session when the command was made; it has no foreign key
because sessions are deleted at sign-out. A desk skipped by a cleaning run before any command existed is a
`desk_commands` row with no session and state `skipped` or `blocked`.
