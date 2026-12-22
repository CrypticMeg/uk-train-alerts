# Design

This explains how UK Train Alerts is meant to work and why. The behaviour is
specified precisely in the Gherkin scenarios in [`features/`](../features/),
which are the reference. This page is the overview.

The repository contains a proof of concept, `check_trains.py`, and components
of the replacement `train_alerts` package. The package does not yet have a
local entry point. The design below is its target.

## The idea

A commuter or other train traveller plans particular journeys. The system
watches those trains and speaks only when something changes materially. The
traveller can then consider alternatives without having to seek out the
information, and silence means nothing has changed.

Every five minutes the system runs one check. For each monitored journey it
asks the Realtime Trains (RTT) API about the train, decides which
notifications are now due, sends them through ntfy, and records only the ones
that were delivered.

## What it tells you

Notifications fall into four groups:

- **Departure.** Whether the train left its origin on time, judged against the
  origin departure time (ODT), even if you board at a later stop. An on-time
  departure is reported once. A train that has not left by its ODT is reported
  once, and again when it does leave.
- **Delay.** Delay at your boarding station, against the boarding departure
  time (BDT), in bands of N minutes. You are told whenever the band changes,
  including when the train is back on time. Changes within a band are not
  reported.
- **Cancellation.** A cancelled, partly cancelled or diverted train is
  reported as soon as it is seen, then no longer monitored. If delivery fails,
  other journey alerts are suppressed and cancellation is retried.
- **Data outage.** If train data cannot be fetched, you are told once per
  outage across all journeys. Recovery requires successful data requests for
  every active journey in one check; a subsequent outage is reported again.

Notifications due for one journey in the same check are combined into one
message.

## Where journeys come from

Journeys come from a calendar (CalDAV) when it is available, and from the
configuration otherwise. The calendar wins when the same train appears in
both.

## When monitoring ends

A journey is no longer monitored once the train has been cancelled, has
departed your boarding station, or has been removed from the calendar.
Before stopping because of boarding departure, the system evaluates whether
an origin-departure notification is due, even when boarding is at a later
station. If that notification cannot be delivered, it is retried at the
next check.

When boarding is at a later station, a boarding-delay notification is not
sent after the train has departed that station.

## Failures

- A notification is recorded as sent only once it is delivered. Otherwise it is
  due again at the next check.
- A train that cannot be found in the data is a system error. It is logged,
  and no notification is sent.
- If no boarding departure forecast or actual time is available, the delay
  decision is skipped; cancellation and origin departure are still checked.

## Structure

Responsibilities are divided between small components, shown in the CRC
cards below: an orchestrator, a journey source, train status, alert rules, a
notifier, a calendar source, configuration and a state store. The alert rules
hold the decisions and have no network access. Everything that talks to the
outside world is an adapter, which is what lets the acceptance tests run
against fakes.

![CRC cards for each component](../diagrams/crc.drawio.svg)

The state diagram shows the states a journey moves through and the rules for
each check.

![State diagram for a monitored journey](../diagrams/state.drawio.svg)

## Deployment

The system runs as a systemd timer every five minutes on a home server,
installed from a Debian package. Run state is kept in PostgreSQL on a separate
server, in the `uk_train_alerts` schema of an existing database. An
administrator creates the schema and grants the application role permission
to use it without creating tables. The administrator is responsible for the
table structure and applies the numbered SQL files in `migrations/`, starting
with `001_create_initial_structure.sql`. The `schema_migrations` table records
each applied version; the highest version is the latest. The application role
needs `USAGE` on the schema and `SELECT`, `INSERT` and `UPDATE` on the state
tables.

The application does not run migrations or verify the schema version. For
packaging, the migration files need to be included and the administrator is
expected to extend the `Makefile` with a `make migrate` target. Before
switching an existing installation, its state needs checking and, if needed,
migrating separately.

Secrets are passed to the service as systemd credentials.

The [RTT API specification](https://realtimetrains.github.io/api-specification/)
lists `data.rtt.io` as the API server. The infrastructure diagram's
`api.rtt.io` label refers to the deprecated API portal and needs updating.

![Infrastructure diagram](../diagrams/infrastructure.drawio.svg)

## Background

The [initial thoughts](initial_thoughts.pdf) pre-date this design.
