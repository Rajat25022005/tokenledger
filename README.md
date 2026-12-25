# TokenLedger — LLM Usage Metering, Billing & Analytics Platform

## Overview

TokenLedger is a backend platform designed to track, manage, and analyze
LLM API usage across multiple organizations.

It focuses on monitoring API requests, tracking token consumption,
calculating usage costs, enforcing organization-level budgets, and
providing analytics for billing and reporting.

## Problem Statement

Applications using Large Language Models generate API requests that
consume input and output tokens.

Organizations need a reliable system to:

- Track API requests and token consumption.
- Calculate usage-based costs.
- Monitor organization-level budgets.
- Maintain accurate billing records.
- Analyze historical usage and spending.
- Provide fast usage and billing reports.

TokenLedger is designed to address these requirements through a
combination of backend APIs, databases, caching, and data processing.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend development and data processing |
| FastAPI | API development |
| MySQL 8 | Transactional database and data warehouse |
| Redis 7 | Caching, rate limiting, and real-time operations |
| Docker Compose | Local infrastructure management |
| SQL | Database design and analytical queries |

## High-Level Architecture

The planned architecture consists of three major layers:

1. **Write Path:** Receives API usage events, applies rate limits
   and budget checks, and stores usage records.

2. **Analytics Layer:** Processes historical usage data through
   ETL pipelines and organizes it for analytical queries.

3. **Read Path:** Uses caching and pre-aggregated data to support
   dashboards and usage reports.

## Project Structure

| Directory | Responsibility |
|---|---|
| `app/` | FastAPI application |
| `sql/` | OLTP and data warehouse SQL |
| `etl/` | Data extraction and transformation |
| `workers/` | Background processing |
| `redis/` | Redis scripts and operations |
| `infra/` | Infrastructure configuration |
| `scripts/` | Utility and automation scripts |
| `benchmarks/` | Performance evaluation |
| `docs/` | Technical documentation |

## Development Status

This project is being developed incrementally.

Implementation, testing, performance measurements, and documentation
will be updated as each development phase is completed.

No benchmark results or performance improvements are claimed until
they have been measured and verified.

## Development Roadmap

- Phase 1: Project setup and OLTP database design.
- Phase 2: SQL queries, indexing, and transaction management.
- Phase 3: Advanced SQL and concurrency handling.
- Phase 4: Data warehouse and dimensional modelling.
- Phase 5: ETL pipelines and analytical queries.
- Phase 6: Redis integration, APIs, and benchmarking.

## Documentation

- `PROJECT_OVERVIEW.md` — Detailed project requirements and architecture.
- `ROADMAP.md` — Development roadmap.
- `docs/` — Technical design and supporting documentation.

## Project Status

Work in Progress.