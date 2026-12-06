# Functionality coverage

Every statement in [`docs/refactor/CurrentFunctionality.txt`](refactor/CurrentFunctionality.txt), and the tests that prove it.

- `api/…` tests are in `tests/api/` and go through the HTTP API with real PostgreSQL, a fake simulator and a fake clock.
- Run them with `docker compose -p smartoffice-test --profile test run --rm --build tests`.
- **Gap** means no automated test proves the statement; the reason is given.

## Accounts and roles

| Statement | Tests |
|---|---|
| Employees and managers sign in with email and password. | `api/test_accounts.py`: `test_employee_signs_in_with_email_and_password`, `test_manager_signs_in_with_the_manager_role`, `test_wrong_password_is_rejected`, `test_unknown_email_gets_the_same_answer_as_a_wrong_password`, `test_email_is_matched_regardless_of_case_and_spaces`, `test_signed_in_user_reads_their_own_identity`, `test_signing_out_ends_the_session` |
| Passwords use Argon2id. | `unit/test_passwords.py`: `test_password_hash_uses_argon2id`, `test_password_hash_verifies_only_the_right_password` |
| Sessions are signed. | `api/test_accounts.py`: `test_tampered_session_cookie_is_rejected`, `test_request_without_a_session_is_unauthenticated`, `test_session_cookie_is_http_only_and_same_site`, `test_session_expires_after_eight_hours`, `test_session_is_still_valid_just_before_eight_hours` |
| Requests are checked for CSRF and origin. | `api/test_accounts.py`: `test_change_without_csrf_token_is_refused`, `test_change_with_another_sessions_csrf_token_is_refused`, `test_change_from_another_origin_is_refused`, `test_change_without_an_origin_header_is_refused`, `test_signing_in_from_another_origin_is_refused` |
| Each person can save their own sitting height, standing height and sitting time limit in minutes. | `api/test_accounts.py`: `test_new_user_has_default_preferences`, `test_user_saves_their_preferences`, `test_preferences_belong_to_one_user`, `test_preferences_outside_the_allowed_range_are_rejected` (4 cases), `test_preferences_must_be_whole_numbers` |
| Managers can see the error history of desks. | `api/test_monitoring.py`: `test_manager_sees_a_desks_error_history`, `test_error_history_records_each_error_once`, `test_error_history_can_be_filtered_to_one_desk`; `api/test_accounts.py`: `test_employee_cannot_read_manager_pages[GET-/api/errors]` |
| Only managers get the group, cleaning and schedule controls. | `api/test_accounts.py`: `test_employee_cannot_read_manager_pages` (errors, schedules, cleaning runs), `test_employee_cannot_start_a_group_move`, `test_employee_cannot_save_a_cleaning_schedule`, `test_employee_cannot_resolve_an_uncertain_command` |

## Monitoring

| Statement | Tests |
|---|---|
| The backend reads desk data from the simulator: discovery, configuration, state, usage and errors. | discovery: `api/test_monitoring.py::test_new_desk_in_the_simulator_takes_the_next_free_position`, `test_desk_missing_from_the_simulator_goes_offline`; configuration: `test_desk_shows_its_name_from_the_simulator`; state: `test_desk_shows_its_height`, `test_desk_posture_follows_the_simulator`; usage: `test_desk_shows_its_usage_counters`; errors: `test_manager_sees_a_desks_error_history` |
| It stores it in PostgreSQL. | Every `api/` test runs against PostgreSQL; `api/test_reminders.py::test_reminder_survives_a_backend_restart` and the restart tests in `api/test_cleaning.py` read state back after a restart. |
| The dashboard shows all seven desks at their saved floor-plan positions. | `api/test_monitoring.py`: `test_dashboard_lists_all_seven_desks`, `test_desks_are_placed_on_the_floor_plan_four_to_a_row`, `test_new_desk_in_the_simulator_takes_the_next_free_position` |
| Each desk shows its height and a posture (seated, standing, moving, error or unknown). | `api/test_monitoring.py`: `test_desk_shows_its_height`, `test_desk_posture_follows_the_simulator` (9 cases), `test_unclaimed_desk_is_standing_from_1000_mm`, `test_claimants_own_heights_decide_seated_or_standing` |
| …and whether the data is fresh, stale or offline. | `api/test_monitoring.py`: `test_desk_data_is_fresh_while_the_simulator_answers`, `test_desk_data_is_still_fresh_four_seconds_into_an_outage`, `test_desk_data_turns_stale_five_seconds_after_the_simulator_stops_answering`, `test_desk_missing_from_the_simulator_goes_offline` |
| Stale data stays visible during an outage and recovers when the desk returns. | `api/test_monitoring.py`: `test_stale_desk_still_shows_its_last_height`, `test_monitoring_reports_degraded_during_a_simulator_outage`, `test_desks_recover_when_the_simulator_answers_again`, `test_offline_desk_comes_back_when_the_simulator_lists_it_again` |
| Collision, overload or lost-position flags put a desk into an error state… | `api/test_monitoring.py`: `test_desk_posture_follows_the_simulator` (anti-collision, upward and downward overload, position lost, collision status), `test_fault_flag_is_reported_as_an_active_fault` |
| …and block movement. | `api/test_movement.py`: `test_desk_in_error_blocks_movement`, `test_fault_during_the_countdown_blocks_the_move`, `test_collision_while_moving_fails_the_command`; `api/test_claims.py::test_desk_in_error_cannot_be_claimed`; `api/test_group_moves.py::test_desk_in_error_is_blocked_while_the_rest_of_the_group_moves` |
| A reading is saved about once a minute. The API serves reading history, but the dashboard does not show it. | **Gap, on purpose.** The brief allows removing reading history and `GET /api/desks/{id}/history`. Removed in the schema commit (PLAN 4.1), with its old test. |

## Desk claims

| Statement | Tests |
|---|---|
| An employee claims one desk and can release it. | `api/test_claims.py`: `test_employee_claims_a_free_desk`, `test_claimed_desk_shows_as_claimed_by_me`, `test_others_see_the_desk_as_claimed_by_someone_else`, `test_claimant_releases_their_desk`, `test_released_desk_can_be_claimed_by_someone_else`, `test_only_the_claimant_can_release_a_desk`, `test_claiming_your_own_desk_again_returns_the_same_claim`, `test_claiming_an_unknown_desk_is_not_found` |
| A person holds one claim at a time… | `api/test_claims.py`: `test_user_cannot_hold_two_claims`, `test_user_with_a_claim_sees_other_desks_as_unavailable` |
| …and a desk has one claimant at a time. | `api/test_claims.py`: `test_second_user_cannot_claim_a_claimed_desk`, `test_two_people_claiming_one_desk_at_once_get_one_claim` |
| (Only a fresh, still, fault-free desk can be claimed.) | `api/test_claims.py`: `test_desk_in_error_cannot_be_claimed`, `test_moving_desk_cannot_be_claimed`, `test_offline_desk_cannot_be_claimed` |

## Sitting reminders

| Statement | Tests |
|---|---|
| Continuous sitting by the claimant is timed against their limit. | `api/test_reminders.py`: `test_dashboard_shows_how_long_the_claimant_has_been_sitting`, `test_only_the_claimant_sees_their_sitting_time`, `test_no_reminder_before_the_sitting_limit`, `test_standing_up_ends_the_sitting_time`, `test_sitting_time_starts_again_after_standing_up`, `test_changing_preferences_starts_the_sitting_time_again` |
| A yellow reminder follows on the Pico and the dashboard. | `api/test_reminders.py`: `test_reminder_appears_on_the_pico_after_the_sitting_limit`, `test_dashboard_shows_the_reminder_once_the_pico_has_it`, `test_dashboard_shows_the_reminder_as_waiting_while_the_pico_is_unplugged`, `test_standing_up_clears_an_unanswered_reminder`, `test_releasing_the_desk_clears_an_unanswered_reminder`. The yellow colour itself is firmware: see Pico below. |
| It can be acknowledged… | `api/test_reminders.py`: `test_short_press_acknowledges_the_reminder`, `test_acknowledged_reminder_does_not_return_while_still_sitting` |
| …or snoozed (10 minutes)… | `api/test_reminders.py`: `test_long_press_snoozes_the_reminder`, `test_snoozed_reminder_returns_after_ten_minutes` |
| …and it survives a backend restart. | `api/test_reminders.py`: `test_reminder_survives_a_backend_restart`, `test_sitting_time_keeps_counting_across_a_backend_restart` |

## Desk movement

| Statement | Tests |
|---|---|
| A claimed desk can be moved to another height. | `api/test_movement.py`: `test_desk_reaches_the_target_and_the_command_completes`, `test_command_history_lists_every_state_it_passed`, `test_employee_cannot_move_a_desk_they_have_not_claimed`, `test_employee_cannot_read_another_persons_command`, `test_target_outside_the_desk_range_is_refused` (2 cases), `test_move_to_the_current_height_does_nothing`, `test_releasing_the_claim_during_the_countdown_blocks_the_move` |
| A red warning goes to the Pico and the dashboard… | `api/test_movement.py`: `test_move_request_starts_with_a_warning`, `test_warning_is_shown_on_the_pico`, `test_warning_is_shown_on_the_claimants_dashboard`. The red LED itself is firmware: see Pico below. |
| …followed by a 10-second countdown. | `api/test_movement.py`: `test_countdown_starts_when_both_warnings_are_received`, `test_nothing_is_sent_during_the_ten_second_countdown`, `test_move_is_sent_when_the_countdown_ends` |
| Cancelling during the countdown stops the move. | `api/test_movement.py`: `test_cancelling_during_the_countdown_stops_the_move`, `test_short_press_on_the_pico_cancels_the_move`, `test_cancelling_after_the_move_was_sent_is_too_late` |
| The move is sent only after the warning has been received. | `api/test_movement.py`: `test_move_is_never_sent_if_the_dashboard_never_shows_the_warning`, `test_move_is_blocked_when_no_pico_is_connected`, `test_unplugging_the_pico_during_the_countdown_blocks_the_move`, `test_closing_the_dashboard_during_the_countdown_blocks_the_move`, `test_stale_desk_blocks_movement` |
| If a desk's outcome is unknown after a crash or an ambiguous response, the command is marked uncertain. | `api/test_movement.py`: `test_backend_crash_after_reserving_the_move_makes_it_uncertain`, `test_unclear_reply_from_the_simulator_makes_the_move_uncertain` (lost reply, other height), `test_uncertain_move_blocks_new_moves_on_that_desk` |
| A manager can then check it and resolve it. | `api/test_movement.py`: `test_manager_resolves_an_uncertain_move_once_the_desk_is_seen_still`, `test_uncertain_move_cannot_be_resolved_before_two_still_observations`, `test_resolving_needs_a_note`, `test_move_that_is_not_uncertain_cannot_be_resolved`, `test_desk_can_move_again_after_its_uncertain_move_is_resolved`; `api/test_accounts.py::test_employee_cannot_resolve_an_uncertain_command` |
| Repeated requests with the same ID do not create duplicate moves. | `api/test_movement.py`: `test_same_request_id_twice_creates_one_move`, `test_same_request_id_sent_twice_at_once_creates_one_move`, `test_same_request_id_with_a_different_height_is_refused`, `test_second_move_while_one_is_active_is_refused`, `test_two_different_moves_at_once_create_one_command` |

## Manager group moves

| Statement | Tests |
|---|---|
| A manager can select one desk, several or all desks and send them to a height… | `api/test_group_moves.py`: `test_all_desks_in_the_group_move_when_the_countdown_ends`, `test_manager_moves_all_desks`, `test_unknown_desk_in_the_selection_is_refused`, `test_invalid_group_move_is_refused` (4 cases), `test_same_request_id_twice_starts_one_group_move`; one desk: `api/test_pico_events.py::test_signing_in_again_makes_you_the_operator_again` |
| …with a warning and a cancel for the whole group. | `api/test_group_moves.py`: `test_group_move_shows_one_warning_for_all_its_desks`, `test_pico_shows_the_group_warning`, `test_nothing_is_sent_during_the_groups_countdown`, `test_one_cancel_on_the_dashboard_stops_the_whole_group`, `test_one_short_press_on_the_pico_stops_the_whole_group`, `test_one_desk_can_be_cancelled_while_the_rest_of_the_group_moves`, `test_second_group_during_a_group_warning_is_blocked` |
| Each desk then shows its own result. | `api/test_group_moves.py`: `test_each_desk_shows_its_own_result`, `test_desk_in_error_is_blocked_while_the_rest_of_the_group_moves` |

## Cleaning schedules

| Statement | Tests |
|---|---|
| A manager saves a schedule with weekdays, start and end times, a raise height (default 1150 mm) and a return height (default 720 mm). | `api/test_cleaning.py`: `test_manager_saves_a_schedule`, `test_schedule_heights_default_to_1150_and_720_mm`, `test_invalid_schedule_is_rejected` (6 cases) |
| The timezone is fixed to Europe/Copenhagen. | `api/test_cleaning.py`: `test_schedule_timezone_is_fixed_to_copenhagen`, `test_preview_shows_the_next_window_in_utc`, `test_preview_flags_a_start_time_skipped_by_the_spring_clock_change` |
| The manager can preview, edit and delete schedules, or use Run now. | preview: `test_preview_shows_the_next_window_in_utc`, `test_preview_skips_days_that_are_not_selected`, `test_preview_flags_a_start_time_skipped_by_the_spring_clock_change`; edit: `test_manager_edits_a_schedule`, `test_editing_an_unknown_schedule_is_not_found`; delete (disables the schedule): `test_deleting_a_schedule_disables_it`; Run now: `test_run_now_raises_every_desk`, `test_same_request_id_twice_starts_one_run` |
| A run raises the eligible desks, then warns again and returns them. | `api/test_cleaning.py`: `test_run_now_raises_every_desk`, `test_run_returns_the_desks_when_its_window_ends`, `test_run_uses_the_schedules_heights`, `test_window_starts_by_itself_at_its_start_time` |
| Each desk records why it succeeded, was skipped or failed. | `api/test_cleaning.py`: `test_desk_in_error_is_left_out_of_the_raise_with_its_reason`, `test_desk_that_was_not_raised_is_skipped_on_return`, `test_desk_claimed_during_the_window_is_not_returned`, `test_desk_moved_by_hand_during_the_window_is_not_returned`, `test_window_is_skipped_when_no_manager_is_the_operator` |
| Runs and individual operations can be cancelled… | `api/test_cleaning.py`: `test_cancelling_the_raise_warning_stops_every_desk`, `test_cancelling_the_return_warning_leaves_the_desks_raised`; `api/test_group_moves.py::test_one_desk_can_be_cancelled_while_the_rest_of_the_group_moves` |
| …and runs missed during downtime are handled. | `api/test_cleaning.py`: `test_window_missed_while_the_backend_was_down_is_recorded_as_missed`, `test_raise_that_cannot_finish_before_the_window_ends_is_not_sent`, `test_return_overdue_after_a_restart_waits_for_a_manager_decision`, `test_manager_authorises_an_overdue_return` |

## Pico and hardware

| Statement | Tests |
|---|---|
| One shared Pico serves the whole office… | `api/test_pico_events.py`: `test_dashboard_names_the_mock_pico_as_the_warning_device`, `test_pico_heartbeat_returns_the_server_time`, `test_pico_with_a_wrong_token_is_rejected`, `test_unknown_pico_is_rejected`, `test_pico_shows_nothing_when_there_is_nothing_to_show`, `test_movement_warning_comes_before_a_sitting_reminder`, `test_movement_warning_cannot_be_acknowledged_like_a_reminder` |
| …in one of two modes. In mock mode a container acts as the Pico. In physical mode a PicoBricks board connects through the USB bridge. | Mock mode: every `api/` test uses the mock Pico's HTTP calls. **Gap:** the API suite runs only `PICO_MODE=mock`; the USB bridge is covered by `unit/test_usb_bridge.py` (frames, forwarding, the pending-cancel journal, settings and the lock file) with a fake serial port. No test runs the `mock-pico` container or a physical board. |
| A Pico that has not sent a heartbeat for six seconds shows as offline. | `api/test_pico_events.py`: `test_pico_still_shows_as_online_five_seconds_after_its_last_heartbeat`, `test_pico_shows_as_offline_six_seconds_after_its_last_heartbeat`, `test_pico_comes_back_online_with_its_next_heartbeat` |
| The button's short press cancels or acknowledges and long press snoozes. | At the API: `api/test_movement.py::test_short_press_on_the_pico_cancels_the_move`, `api/test_group_moves.py::test_one_short_press_on_the_pico_stops_the_whole_group`, `api/test_reminders.py::test_short_press_acknowledges_the_reminder`, `test_long_press_snoozes_the_reminder`. **Gap:** the press-to-action mapping lives in `tools/mock-pico/main.py` and the firmware; the test fixture repeats the mock's mapping but no test runs the mock's own code. |
| On the board, the red LED and buzzer give the warning. A flashing pixel on GP6 gives the yellow reminder. | **Gap:** firmware behaviour (`embedded/src`), not testable without the board. The firmware is not changed by this refactor. |
| The operator needs to be an active session, because the single board follows whoever is the current operator. | `api/test_pico_events.py`: `test_last_person_to_sign_in_becomes_the_operator`, `test_signing_in_again_makes_you_the_operator_again`, `test_operator_signing_out_leaves_no_operator`, `test_someone_else_signing_out_keeps_the_operator`, `test_new_sign_in_during_the_countdown_blocks_the_move`, `test_pico_shows_a_reminder_only_while_its_owner_is_the_operator`, `test_reminder_returns_to_the_pico_when_its_owner_signs_in_again`; `api/test_cleaning.py::test_window_is_skipped_when_no_manager_is_the_operator` |

## Operations

| Statement | Tests |
|---|---|
| The backend has live and ready health checks. | `api/test_operations.py`: `test_live_check_answers_without_signing_in`, `test_ready_check_answers_when_the_database_is_migrated`, `test_api_responses_are_not_cached` |
| Migrations run at startup… | Partly: each test worker builds its database with `alembic upgrade head` (in `tests/conftest.py`), so every run proves the migrations build the schema from empty. **Gap:** running them at container start is the Dockerfile `CMD`, which only a full `docker compose up` exercises. |
| …and the demo accounts are seeded by a repeatable script. | Now a step of backend startup (`python -m src.demo` in the Dockerfile `CMD`). `api/test_operations.py`: `test_seeded_demo_manager_can_sign_in`, `test_seeding_demo_accounts_twice_is_harmless`, `test_seeding_again_keeps_an_existing_password`; `unit/test_config.py`: `test_half_configured_demo_accounts_stop_startup`, `test_empty_demo_settings_create_no_accounts`, `test_committed_demo_passwords_are_refused_in_production`. **Gap:** that startup runs the step is the Dockerfile `CMD`, exercised only by a full `docker compose up`. |
| One command runs the whole test suite (the statement names the old Windows script, removed in Phase 4; see `refactor/CHANGES.md`). | `docker compose -p smartoffice-test --profile test run --rm --build tests` runs every API and unit test, the USB bridge's included; `frontend-tests` runs the dashboard's. CI runs the same commands. |

## Not covered by the API suite

- **Browser flows** (the React dashboard in a real browser): not tested. Component tests (Vitest with jsdom, the API mocked) cover the floor plan and desk detail (`FloorPlan.test.jsx`), signing in and claiming or releasing a desk (`AccountPanel.test.jsx`), the movement warning's receipt, countdown and cancel (`EventPanel.test.jsx`) and the operation results (`OperationResults.test.jsx`). An end-to-end check against the running stack is the optional smoke test in `refactor/PLAN.md` section 12.
- **Physical Pico**: needs the board; not testable here.
