# Agent and decision layer

Router, fixed safety rules, MCP server and LLM agent (docs/milestone2-architecture.md, sections 3.1 and 4).

## Contracts already fixed
* Commands: `LIMIT_CURRENT_20`, `LIMIT_CURRENT_30`, `RESCHEDULE_CHARGING`, `OPEN_MAINTENANCE_TICKET`.
* Read tools: `get_cell_history`, `get_forecast`, `get_trip_context`.
* Checks before a command leaves: A1 whitelist, A2 parameters, A3 incident open / one action, A4 vehicle state, A5 10 s deadline.
* Records: PostgreSQL tables `incidents` and `audit_log` (`db/init.sql`).

## Next tasks (plan, Weeks 10 and 12)
1. Safety-rule table (`config/` or `rules.py`) and the rules-only loop: incident → rule → webhook → simulator.
2. MCP server exposing the read tools and the four action tools, with checks A1–A5.
3. LLM agent with a fixed system prompt (in the repo), temperature 0, pinned model version.
4. Fallback when the answer is invalid or later than 10 s; write every step to `audit_log`.
