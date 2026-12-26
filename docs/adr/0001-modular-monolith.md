²

# ADR-0001: Modular monolith in one repository

**Status:** Proposed
**Date:** 2026-12-16
**Deciders:** the four team members

## Context

Four students, four modules, one mandatory end-to-end demo. The modules exchange small
structured objects. There is no scaling requirement.

## Decision

One repository, one FastAPI process, one folder per module, shared Pydantic contracts,
one React frontend.

## Options considered

| Option                        | Complexity                | Integration risk       | Team fit               |
| ----------------------------- | ------------------------- | ---------------------- | ---------------------- |
| A. Modular monolith, one repo | Low                       | Low: tested together   | Good                   |
| B. One service per module     | High: network, deployment | Medium                 | Poor for this timeline |
| C. One repository per student | Medium                    | High: late integration | Poor                   |

## Consequences

- Easier: running the demo, changing a contract, reviewing each other's work.
- Harder: heavy AI libraries share one environment (kept in `requirements-ai.txt`).
- Revisit if a model needs its own GPU service.
