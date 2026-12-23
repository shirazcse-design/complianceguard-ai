# ADR-0025: A local demo console: scripted and replayed agents, real queues, no model calls

- **Status:** Accepted (Phase 16)
- **Date:** 2026-12-22

## Context
Every use case could be demonstrated only from the terminal, except UC1's review UI. The hosted Claude dashboard explains the use cases but can't run anything: it is a sandboxed page with no access to the code, the local app or any credentials. The owner wants to run each use case's demo from a browser, without paid calls.

## Decisions
1. **Extend the local Streamlit UI into a console**, started with one command (`.venv/bin/python -m complianceguard.app.console`). It runs the FastAPI app in-process with a fresh in-memory store and no `.env`, like the existing in-process test mode. There is no hosted deployment.
2. **Two run modes, neither of which calls a model:**
   - **Scripted:** the use case's deterministic reference agent runs through the real tools, code checks and queue. A recording wrapper turns each tool call and result into a step. It accepts only `ScriptedModel`, so a paid client can't be passed in.
   - **Replay:** a live run stored by an evaluation (`docs/reports/phase11-15`) is rebuilt into the same queue item, with its recorded checks, tokens, latency and Langfuse trace id. A replayed item gets its own id (`-replay`), so it can sit beside a scripted run of the same case.
   - There is no live mode, by the owner's choice.
3. **Decisions use the existing endpoints and rules.** The console adds `/demo/cases` and `/demo/run` (plus read-only `/demo/uc1-replays` and `/demo/uc3`), mounted only when `create_app(demo_console=True)`. A run only creates drafts. Ticket decisions, sign-off, access-review decisions and onboarding approval go through their own endpoints, roles and segregation of duties.
4. **Scope and permissions:**
   - The case list is filtered by the signed-in user's tenant; another tenant's case returns 404. Labelled UC5 questions are listed only for the user who asks them.
   - Running needs `run_demo_agent` (a new tenant-scoped action held by analysts and control owners) or, for UC5, `ask_copilot`. GRC leaders, auditors and the agent identity can't start runs.
   - The request body takes only `use_case`, `case_id` and `mode`; extra fields are rejected.
   - Every run is audited (`demo.run`).
5. **UC5 in the console uses the scripted copilot** for `POST /ask`: labelled questions are answered through the real gate and checks, and anything else is declined.

6. **UC1–UC5 only (owner's decision, 2026-12-22).** The UC6 and UC7 tabs were removed from the console. Their code, evaluations and decision endpoints are unchanged, and the console backend can still run them, so restoring the tabs is a UI change only.

## Consequences
- **Interview-safe:** replay shows real model output, checks and trace ids at no cost, and scripted runs show the full tool-by-tool flow.
- **Not a measurement:** the scripted agent knows the labels, so console results demonstrate the pipeline, not model quality. The measured numbers stay in the phase reports.
- **Replay is only as complete as what was stored:** UC2 adversarial events have no stored ticket, so they run scripted only; UC1 and UC3 replays are read-only views.
- **Local only:** anyone running it needs the repository and its Python environment.
