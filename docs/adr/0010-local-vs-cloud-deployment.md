# ADR-0010: Local vs cloud deployment

- **Status:** Accepted (local now); cloud is proposed
- **Date:** 2026-12-17

## Context
PRD §6/§19 propose Azure Container Apps, with the path local tests → staging → smoke and eval gates → approved release. The constraints are no additional paid Azure resources without approval and a proposed budget of $50/month per product.

## Options
1. Local only.
2. Cloud from the start.
3. Local first, with cloud deployment after the release benchmark.

## Decision
Use option 3.
- **Local first:** develop and evaluate locally, with Foundry and Langfuse as the only cloud dependencies.
- **Cloud (Phase 9):** an Azure Container Apps deployment, using managed identity for Foundry and Key Vault for secrets.
- **Gate:** the cloud deployment happens **only after explicit approval and a cost review**.

## Rationale
- **Reproducibility:** locally, tests and evals run offline and are reproducible.
- **Cost:** spend stays near zero until the product is worth demonstrating.
- **Demo:** a cloud deployment is still planned, to show production readiness.

## Tradeoffs
- Late discovery of cloud-specific issues such as auth, networking and cold starts.
- Mitigated by a staging smoke test.

## Reconsider when
- A hosted demo is needed for interviews before Phase 9.
- Reviewers need shared access.
- The local setup can't reproduce cloud behavior (for example Entra ID app auth).
