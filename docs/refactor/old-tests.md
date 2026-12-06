# Old tests and their replacements

Every test in `tests/integration/` and `backend/tests/` next to the new test(s) that cover the same behaviour. New tests are in `tests/api/` unless marked `unit/`. All new tests named here pass on commit `pre-schema-change` plus the gap tests added after it (`4e28f09` and the commit that adds this file), before any schema change.

**No replacement** marks behaviour that the new suite does not cover, with the reason.

## tests/integration/test_commands.py

| Old test | What it checked | New test(s) |
|---|---|---|
| `test_roles_idempotency_and_receipt_deadline` | employee without claim refused | `test_movement::test_employee_cannot_move_a_desk_they_have_not_claimed` |
| | target out of range | `test_movement::test_target_outside_the_desk_range_is_refused` |
| | move to current height is `no_op` | `test_movement::test_move_to_the_current_height_does_nothing` |
| | same request ID at once → one command | `test_movement::test_same_request_id_sent_twice_at_once_creates_one_move` |
| | same request ID, other height → conflict | `test_movement::test_same_request_id_with_a_different_height_is_refused` |
| | second active command refused | `test_movement::test_second_move_while_one_is_active_is_refused` |
| | claim released → `claim_changed` | `test_movement::test_releasing_the_claim_during_the_countdown_blocks_the_move` |
| | two different moves at once → one | `test_movement::test_two_different_moves_at_once_create_one_command` |
| | receipt for another command refused | `test_movement::test_dashboard_confirming_a_warning_for_another_command_is_refused` |
| | Pico cannot acknowledge a movement warning | `test_pico_events::test_movement_warning_cannot_be_acknowledged_like_a_reminder` |
| | countdown is 10 s from the last receipt | `test_movement::test_countdown_starts_when_both_warnings_are_received` |
| | repeated receipt does not move the deadline | `test_movement::test_confirming_the_warning_again_does_not_extend_the_countdown` |
| | nothing sent before, one PUT at the end | `test_movement::test_nothing_is_sent_during_the_ten_second_countdown`, `test_move_is_sent_when_the_countdown_ends` |
| | too late to cancel once moving | `test_movement::test_cancelling_after_the_move_was_sent_is_too_late` |
| | completes on a still reading at target; history | `test_movement::test_desk_reaches_the_target_and_the_command_completes`, `test_command_history_lists_every_state_it_passed` |
| `test_block_without_put[missing_pico]` | Pico never confirms → `receipt_timeout` | `test_movement::test_move_is_never_sent_if_the_pico_never_shows_the_warning` |
| `[missing_console]` | dashboard never confirms → `receipt_timeout` | `test_movement::test_move_is_never_sent_if_the_dashboard_never_shows_the_warning` |
| `[hidden]` | dashboard closed → `console_unavailable` | `test_movement::test_closing_the_dashboard_during_the_countdown_blocks_the_move` |
| `[device]` | Pico heartbeat stops → `device_offline` | `test_movement::test_unplugging_the_pico_during_the_countdown_blocks_the_move` |
| `[gap]` | telemetry stops → `stale` | `test_movement::test_stale_desk_blocks_movement` |
| `[reconnect]` | Pico lease restarted after its receipt → `device_disconnected` | `test_movement::test_backend_restart_during_the_countdown_blocks_the_move`. A heartbeat gap without a restart is blocked earlier as `device_offline` (dispatch runs every second), see `[device]` |
| `[new_console_lease]` | dashboard lease restarted → `console_unavailable` | `test_movement::test_closing_the_dashboard_during_the_countdown_blocks_the_move`, `test_backend_restart_during_the_countdown_blocks_the_move` |
| `test_uncertain_write_and_review[lost]` | reply lost → `unconfirmed_put` | `test_movement::test_unclear_reply_from_the_simulator_makes_the_move_uncertain[reply lost]` |
| `[malformed]` | malformed reply → `unconfirmed_put` | `unit/test_simulator_client::test_move_reply_without_a_whole_number_height_is_unconfirmed` (the client turns it into the same error as a lost reply) |
| `[mismatch]` | other height → `target_mismatch` | `test_movement::test_unclear_reply_from_the_simulator_makes_the_move_uncertain[reply with another height]` |
| | uncertain blocks new moves | `test_movement::test_uncertain_move_blocks_new_moves_on_that_desk` |
| | only a manager resolves; needs two still readings; history | `test_accounts::test_employee_cannot_resolve_an_uncertain_command`, `test_movement::test_uncertain_move_cannot_be_resolved_before_two_still_observations`, `test_manager_resolves_an_uncertain_move_once_the_desk_is_seen_still` |
| | history row carries `reviewer_id` and `observed_mm` | **No replacement, by approved decision** (PLAN 4.1: history items lose these fields) |
| `test_after_dispatch_collision_and_lost_telemetry` | collision while moving → `failed` | `test_movement::test_collision_while_moving_fails_the_command` |
| | telemetry lost while moving → `uncertain` | `test_movement::test_losing_sight_of_a_moving_desk_makes_the_move_uncertain` |
| `test_cancel_dispatch_races` | cancel and dispatch at once: either cancelled and unsent, or 409 and sent once | `test_movement::test_cancel_at_the_moment_the_countdown_ends_sends_at_most_once[cancel first, dispatch first]` |
| `test_reservation_rechecks_and_blocks_known_unsent` | conditions checked again between reservation and PUT | `test_movement::test_closing_the_dashboard_after_the_move_is_reserved_still_blocks_it` (uses one PLUMBING helper to stop dispatch between the two steps) |
| `test_slow_inflight_read_and_settle_timeout` | a reading started before acceptance cannot complete | `test_movement::test_reading_that_started_before_the_move_was_accepted_does_not_complete_it` |
| | no settle in 35 s → `settle_timeout` | `test_movement::test_move_that_does_not_settle_within_35_seconds_becomes_uncertain` |
| `test_shared_board_routes_only_the_selected_command` | physical board bound to another desk gets every desk's warning; the other board is refused | **Obsolete by approved decision** (PLAN 3: `pico_devices` and per-desk binding are dropped; one board from `.env`). Remaining parts: `test_pico_events::test_pico_with_a_wrong_token_is_rejected`, `test_unknown_pico_is_rejected`, `test_movement::test_short_press_on_the_pico_cancels_the_move`, `test_last_person_to_sign_in_becomes_the_operator` |
| `test_backend_killed_after_reservation` | deleted in `8a5d14b` | `test_movement::test_backend_crash_after_reserving_the_move_makes_it_uncertain` |

## tests/integration/test_cleaning.py

| Old test | What it checked | New test(s) |
|---|---|---|
| `test_two_legs_restart_and_intervening_move` | the scheduled window fires once, even after a scheduler restart | `test_cleaning::test_window_starts_by_itself_at_its_start_time`, `test_window_starts_only_once_even_after_a_restart` |
| | editing/disabling the schedule does not change the running run | `test_cleaning::test_editing_the_schedule_during_a_run_keeps_the_runs_return_height` |
| | desk moved and moved back → not returned | `test_cleaning::test_desk_moved_by_hand_during_the_window_is_not_returned`, `test_desk_moved_away_and_back_during_the_window_is_not_returned` |
| | claim and release in the window → not returned | `test_cleaning::test_desk_claimed_and_released_during_the_window_is_not_returned` |
| | return has its own warning; untouched desks return | `test_cleaning::test_run_returns_the_desks_when_its_window_ends` |
| `test_group_blocks_and_overlap` | employee cannot start a group | `test_accounts::test_employee_cannot_start_a_group_move` |
| | same request ID → same run | `test_group_moves::test_same_request_id_twice_starts_one_group_move` |
| | personal move during a group warning refused | `test_group_moves::test_personal_move_during_a_group_warning_is_refused` |
| | overlapping group → `warning_device_busy` | `test_group_moves::test_second_group_during_a_group_warning_is_blocked` |
| `[cancel]` | Pico cancel stops all; repeat is harmless | `test_group_moves::test_one_short_press_on_the_pico_stops_the_whole_group`, `test_pico_events::test_pico_repeating_a_cancel_is_harmless` |
| `[usb]` | Pico lost → `device_offline` | `test_group_moves::test_unplugging_the_pico_during_the_groups_countdown_blocks_every_desk` |
| `[missing]` | dashboard never shows → `receipt_timeout` | `test_group_moves::test_group_is_never_sent_if_the_managers_dashboard_never_shows_the_warning` |
| `[switch]` | operator changes → `active_user_changed` | `test_group_moves::test_new_sign_in_during_the_groups_countdown_blocks_every_desk` |
| `test_partial_run_now_and_missed_occurrence` | Run now; desk in error left out | `test_cleaning::test_run_now_raises_every_desk`, `test_desk_in_error_is_left_out_of_the_raise_with_its_reason` |
| | same request ID → same run | `test_cleaning::test_same_request_id_twice_starts_one_run` |
| | missed window recorded | `test_cleaning::test_window_missed_while_the_backend_was_down_is_recorded_as_missed` |
| | overdue return waits for a manager; authorising twice is harmless | `test_cleaning::test_return_overdue_after_a_restart_waits_for_a_manager_decision`, `test_manager_authorises_an_overdue_return`, `test_authorising_an_overdue_return_twice_returns_the_desks_once` |
| `test_cancel_one_raise_and_require_new_return_decision_after_restart` | one cancelled raise is not returned | `test_cleaning::test_desk_that_was_not_raised_is_skipped_on_return`, `test_group_moves::test_one_desk_can_be_cancelled_while_the_rest_of_the_group_moves` |
| | return after restart needs a decision | as above |
| `test_two_simultaneous_group_requests_have_one_warning` | two at once → one warning | `test_group_moves::test_two_group_moves_requested_at_once_show_one_warning` |
| `test_late_raise_cannot_dispatch_after_end` | `cleaning_window_ended` | `test_cleaning::test_raise_that_cannot_finish_before_the_window_ends_is_not_sent` |
| `test_return_has_its_own_cancellation` | cancelling the return leaves desks raised; the raise can no longer be cancelled | `test_cleaning::test_cancelling_the_return_warning_leaves_the_desks_raised`, `test_cancelling_a_raise_that_has_finished_is_too_late` |
| `test_restart_gap_checks_simulator_activation_counters` | unobserved move caught by counters | `test_cleaning::test_desk_moved_away_and_back_during_the_window_is_not_returned` |
| `test_copenhagen_clock_transitions_and_overnight` | spring gap start, spring gap return, autumn repeat, overnight end | `test_cleaning::test_preview_flags_a_start_time_skipped_by_the_spring_clock_change`, `test_preview_moves_a_return_time_skipped_by_the_spring_clock_change`, `test_preview_uses_the_first_of_two_repeated_times_in_autumn`, `test_preview_shows_the_next_window_in_utc` |

## tests/integration/test_identity.py

| Old test | What it checked | New test(s) |
|---|---|---|
| `test_session_role_and_csrf_boundaries` | anonymous requests 401 | `test_accounts::test_request_without_a_session_is_unauthenticated` |
| | login fields and cookie flags (HttpOnly, SameSite=Lax, Max-Age) | `test_accounts::test_signed_in_user_reads_their_own_identity`, `test_session_cookie_is_http_only_and_same_site`, `test_session_cookie_lasts_eight_hours` |
| | tampered cookie 401 | `test_accounts::test_tampered_session_cookie_is_rejected` |
| | employee refused manager pages | `test_accounts::test_employee_cannot_read_manager_pages` |
| | missing/wrong/other session's CSRF, wrong or missing Origin → 403 | `test_accounts::test_change_without_csrf_token_is_refused`, `test_change_with_another_sessions_csrf_token_is_refused`, `test_change_from_another_origin_is_refused`, `test_change_without_an_origin_header_is_refused`, `test_signing_out_needs_the_csrf_token` |
| | logout ends the session | `test_accounts::test_signing_out_ends_the_session` |
| | role change applies at once | `test_accounts::test_role_change_takes_effect_on_the_next_request` |
| | expired session 401 | `test_accounts::test_session_expires_after_eight_hours` |
| `test_claim_races_preferences_and_seed` | two claims of one desk at once → one | `test_claims::test_two_people_claiming_one_desk_at_once_get_one_claim` |
| | re-claim returns the same claim; views | `test_claims::test_claiming_your_own_desk_again_returns_the_same_claim`, `test_claimed_desk_shows_as_claimed_by_me`, `test_others_see_the_desk_as_claimed_by_someone_else` |
| | others do not see the claimant's identity | `test_claims::test_others_do_not_see_who_claimed_a_desk` |
| | only the claimant releases; releasing twice refused | `test_claims::test_only_the_claimant_can_release_a_desk`, `test_releasing_a_desk_twice_is_refused` |
| | the two partial unique indexes reject a second active claim, checked with raw SQL | Partly: the API race test proves one claim per desk; `test_schema::test_migrations_build_exactly_the_schema_the_code_expects` proves the indexes exist as modelled. **No test inserts past the service with raw SQL.** |
| | one claim per user | `test_claims::test_user_cannot_hold_two_claims` |
| | preference defaults, validation, saving | `test_accounts::test_new_user_has_default_preferences`, `test_preferences_outside_the_allowed_range_are_rejected`, `test_preferences_must_be_whole_numbers`, `test_user_saves_their_preferences`, `test_preferences_belong_to_one_user` |
| | saving preferences restarts interpretation | `test_reminders::test_changing_preferences_starts_the_sitting_time_again` |
| | seeding twice keeps users and hashes | `test_operations::test_seeding_demo_accounts_twice_is_harmless`, `test_seeding_again_keeps_an_existing_password`, `unit/test_passwords::*` |

## tests/integration/test_sitting_clock.py

| What it checked | New test(s) |
|---|---|
| sitting seconds shown to the claimant | `test_reminders::test_dashboard_shows_how_long_the_claimant_has_been_sitting` |
| no reminder before the limit; one at the limit; survives restart | `test_reminders::test_no_reminder_before_the_sitting_limit`, `test_reminder_appears_on_the_pico_after_the_sitting_limit`, `test_reminder_survives_a_backend_restart`, `test_sitting_time_keeps_counting_across_a_backend_restart` |
| snooze → back after 10 min; acknowledge → not again | `test_reminders::test_long_press_snoozes_the_reminder`, `test_snoozed_reminder_returns_after_ten_minutes`, `test_short_press_acknowledges_the_reminder`, `test_acknowledged_reminder_does_not_return_while_still_sitting` |
| episode ends on standing, moving, error, unknown, offline, stale, preferences change, release | `test_reminders::test_standing_up_clears_an_unanswered_reminder`, `test_reminder_is_cleared_when_the_desk_stops_reading_as_seated[moving, error, unknown status]`, `test_reminder_is_cleared_when_the_desk_goes_offline`, `test_reminder_is_cleared_when_the_desk_data_turns_stale`, `test_changing_preferences_starts_the_sitting_time_again`, `test_releasing_the_desk_clears_an_unanswered_reminder` |
| answering a cleared reminder → 409 | `test_reminders::test_answering_a_cleared_reminder_is_refused` |
| stored `end_reason` per cause, event `response = 'expired'` | **No replacement**: not visible through the API; the API tests check the visible effect (reminder gone, answer refused) |

## tests/integration/test_sitting_mock.py

| What it checked | New test(s) |
|---|---|
| reminder waits while the Pico is unplugged, then shows | `test_reminders::test_dashboard_shows_the_reminder_as_waiting_while_the_pico_is_unplugged`, `test_dashboard_shows_the_reminder_once_the_pico_has_it` |
| another operator's Pico cannot answer it | `test_pico_events::test_pico_shows_a_reminder_only_while_its_owner_is_the_operator` |
| short press acknowledges | `test_reminders::test_short_press_acknowledges_the_reminder` |
| **the real `tools/mock-pico` process**: button input mapped to actions, LED colour output | **No replacement.** The new suite uses an in-test Pico client. Already listed as a gap in `docs/functionality-coverage.md` |

## tests/integration/test_delivery.py

| What it checked | New test(s) |
|---|---|
| diagnostic warnings and nudges | **Removed feature** (allowed by the brief) |
| wrong token 401 | `test_pico_events::test_pico_with_a_wrong_token_is_rejected` |
| a second board of the other kind is refused | **Obsolete** (one board from `.env`; PLAN 3) |
| a dashboard that is not open cannot confirm | `test_movement::test_dashboard_that_is_not_open_cannot_confirm_a_warning` |
| repeated delivered/cancel from the Pico is harmless | `test_pico_events::test_pico_repeating_a_cancel_is_harmless` |
| snooze then acknowledge → 409 | `test_reminders::test_snoozed_reminder_cannot_then_be_acknowledged` |
| Pico online/offline after 6 s | `test_pico_events::test_pico_still_shows_as_online_five_seconds_after_its_last_heartbeat`, `test_pico_shows_as_offline_six_seconds_after_its_last_heartbeat` |

## tests/integration/test_slice.py

| Old test | New test(s) |
|---|---|
| `test_source_database_api_and_frontend_proxy_agree` | The API side is covered by `test_monitoring::test_dashboard_lists_all_seven_desks`, `test_desk_shows_its_height`, `test_operations::test_ready_check_answers_when_the_database_is_migrated`. **No replacement** for the end-to-end part: the real WiFi2BLE simulator and the Vite proxy (`frontend:5173/api`) are not in the test profile. |
| `test_history_and_error_contracts` | history: **removed feature** (approved). Errors: `test_monitoring::test_manager_sees_a_desks_error_history`, `test_error_history_records_each_error_once`, `test_error_history_can_be_filtered_to_one_desk`, `test_error_history_limit_must_be_between_1_and_200` |

## tests/integration/test_migration.py

| Old test | New test(s) |
|---|---|
| `test_upgrade_preserves_stage1_identity_and_history` | **Removed by the brief** (migrations squash to one baseline). `test_schema::test_migrations_build_exactly_the_schema_the_code_expects`; every test worker builds its database with `alembic upgrade head`. |

## backend/tests/test_accounts.py

| Old test | New test(s) |
|---|---|
| `test_unusable_observation_prevents_claim` (9 cases) | `test_claims::test_desk_in_error_cannot_be_claimed`, `test_moving_desk_cannot_be_claimed`, `test_offline_desk_cannot_be_claimed`, `test_desk_with_stale_data_cannot_be_claimed`, `test_desk_with_an_unrecognised_status_cannot_be_claimed`. The `height_mm = None` case cannot occur: the simulator client rejects such a reply (`unit/test_simulator_client::test_reply_with_a_wrongly_typed_field_is_rejected`). |
| `test_desk_claim_status_is_independent_of_claim_eligibility` | `test_claims::test_claimed_desk_shows_as_claimed_by_me`, `test_others_see_the_desk_as_claimed_by_someone_else`, `test_user_with_a_claim_sees_other_desks_as_unavailable`, `test_others_do_not_see_who_claimed_a_desk` |
| `test_claim_midpoint_includes_equality_without_overriding_freshness_or_faults` | `test_monitoring::test_claimants_own_heights_decide_seated_or_standing`, `test_claimants_midpoint_itself_counts_as_standing`, `test_unclaimed_desk_is_standing_from_1000_mm`, `test_desk_posture_follows_the_simulator`, `test_desk_data_turns_stale_five_seconds_after_the_simulator_stops_answering` |
| `test_https_cookie_and_cross_origin_login` | `test_accounts::test_session_cookie_is_secure_over_https`, `test_signing_in_from_another_origin_is_refused` |

## backend/tests/test_monitoring.py

| Old test | New test(s) |
|---|---|
| `test_routes_poll_all_and_read_persisted_state_during_source_failure` | `test_monitoring::test_dashboard_lists_all_seven_desks`, `test_desk_posture_follows_the_simulator[moving]`, `test_desk_data_turns_stale_five_seconds_after_the_simulator_stops_answering`, `test_desk_missing_from_the_simulator_goes_offline`, `test_stale_desk_still_shows_its_last_height`, `test_rejected_simulator_key_is_reported` |
| `test_sampling_and_404_backoff` | sampling: **removed feature** (`desk_readings`). Errors once: `test_error_history_records_each_error_once`. Reset re-records: `test_error_seen_again_after_a_simulator_reset_is_recorded_again`. Epoch bump: **removed by approved decision** (`SIMULATOR_EPOCH`). 404 backoff and offline: `test_desk_that_cannot_be_read_is_retried_less_and_less_often`, `test_desk_that_answers_not_found_goes_offline` |
| `test_precedence` (8 cases) | `test_monitoring::test_desk_posture_follows_the_simulator` (9 cases), stale/offline tests above |
| `test_two_read_limit_and_malformed_desk_does_not_block_others` | `test_monitoring::test_simulator_is_asked_about_at_most_two_desks_at_once`, `test_one_desk_sending_bad_data_does_not_stop_the_others` |
| `test_invalid_telemetry_is_rejected` (4 cases) | `unit/test_simulator_client::test_reply_with_a_wrongly_typed_field_is_rejected` (4 cases) |
| `test_database_credentials_are_not_interpreted_as_url_syntax` | `unit/test_config::test_database_password_with_url_characters_is_used_as_written` |

## Non-pytest scripts in tests/integration/

`fleet_gate.py`, `handover_browser_gate.py`, `cleaning_browser_gate.py` (Playwright), `physical_move_gate.py`, `physical_group_gate.py` (real board): deleted by brief default 6. They were not part of any automated run. **No replacement**: browser and physical-board flows are not testable here.

## Summary of what has no replacement

1. The end-to-end slice against the real simulator and the Vite proxy (`test_slice`).
2. The real `tools/mock-pico` process: button mapping and LED output (`test_sitting_mock`).
3. Raw-SQL checks of the two claim indexes (`test_identity`). The API race and the schema check cover the effect.
4. Stored `end_reason` and `response = 'expired'` per cause (`test_sitting_clock`). Not visible through the API.
5. Removed or changed by approved decisions: reading history and sampling, diagnostics, two boards of different kinds, `SIMULATOR_EPOCH`, `reviewer_id`/`observed_mm` in history items, migration-upgrade test.
6. The browser and physical gate scripts.
