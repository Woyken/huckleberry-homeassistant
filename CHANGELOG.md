# Changelog

All notable changes to the Huckleberry integration are recorded in this file. Fragments reviewed per pull request live in `changelog.d/`; see [RELEASE.md](RELEASE.md) for the release process.

<!-- towncrier release notes start -->

# Huckleberry 0.7.0 (2026-12-30)

## Added

- Add reauthentication, per-account service routing, and a child photo image entity, and stop exposing child photo URLs in entity attributes or device links. (#124)


# Huckleberry 0.6.3 (2026-12-30)

## Fixed

- Update `huckleberry-api` to 0.5.3 so accounts with a legacy string `lastInsightRequest` from older Huckleberry app versions can complete setup and child listeners. (#128)

## Other

- #129


# Huckleberry 0.6.2 (2026-12-05)

## Other

- #119


# Huckleberry 0.6.1 (2026-11-17)

## Fixed

- Update `huckleberry-api` to 0.5.2 so `huckleberry.log_medication`, growth, and temperature logging keep working after a growth entry is recorded in the Huckleberry app. (#118)


# Huckleberry 0.6.0 (2026-11-16)

## Added

- Add `huckleberry.log_medication` service for logging medication doses by name, reusing or creating the medication automatically. (#115)


# Huckleberry 0.5.12 (2026-11-14)

## Fixed

- Update `huckleberry-api` to 0.5.1 so logging a medication dose in the Huckleberry app no longer stops the health listener and leaves medication sensors unknown. (#111)


# Huckleberry 0.5.11 (2026-11-13)

## Added

- Add an optional `start_time` to the diaper, potty, growth, pumping and solids logging services so those events can be recorded after the fact. All event logging services now reject start times in the future. (#61)

## Other

- #13, #25, #36, #39, #43, #46, #95, #96, #97, #98, #99, #100, #101, #104, #106


# Huckleberry 0.5.10 (2026-11-03)

## Added

- Add `huckleberry.log_temperature` service for logging body-temperature readings. (#93)


# Huckleberry 0.5.9 (2026-10-30)

## Fixed

- Update `huckleberry-api` to 0.4.11, which requires `google-api-core>=2.28.0` and normalizes legacy millisecond feed start times. (#90)


# Huckleberry 0.5.8 (2026-10-30)

## Fixed

- Require `google-api-core>=2.28.0` so the integration loads with recent `google-cloud-firestore` releases. (#88)

## Other

- #86


# Huckleberry 0.5.7 (2026-10-29)

## Added

- Show pump, activity, medication, temperature, potty, and fuller event details in each child's calendar. (#81)
- Add an optional `start_time` to the `huckleberry.log_activity` service so activities can be logged after the fact. (#83)
- Add activity timer and last-completed-session sensors for bath, brush teeth, indoor play, outdoor play, screen time, skin to skin, story time, and tummy time, with each activity mode sensor disabled until that mode has a recorded session. (#84)


# Huckleberry 0.5.6 (2026-10-25)

## Added

- Add a `huckleberry.log_sleep` service to record a finished sleep with explicit start and end times without using the live timer. (#62)
- Allow `log_bottle` to receive an optional `start_time` so feeds can be logged after they happened. (#77)
- Add optional start and end times to the sleep and nursing services, plus optional notes for `complete_sleep` and `log_bottle`, using huckleberry-api 0.4.9. (#79)

## Fixed

- Starting the sleep switch while a sleep session is paused now saves the paused session before starting a new one. (#78)


# Huckleberry 0.5.5 (2026-10-19)

## Other

- #73, #74
