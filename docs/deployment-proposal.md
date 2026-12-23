# Proposed Azure demo deployment (Phase 9). NOT DEPLOYED

**Status:** proposal only. Nothing in this document has been run against Azure. Deploying it needs the repo owner's explicit approval after a cost review (PRD §20: a proposed cap of $50/month). All data is synthetic.

## What's validated offline
| Check | Result (2026-12-18) |
|---|---|
| `az bicep build --file infra/main.bicep` | Compiles, no warnings (Bicep CLI 0.50.24; the compiler download doesn't touch any subscription) |
| `az bicep build-params --file infra/main.bicepparam` | Compiles |
| `az bicep lint --file infra/main.bicep` | No findings |
| `docker build -f docker/api.Dockerfile .` and a local run | `/health` OK; dev login and case listing work; runs as uid 10001; image has no `.env` and no `data/private`; no secret or token strings in logs |
| `docker build -f docker/ui.Dockerfile .` and a local run | Streamlit health OK; runs as uid 10001 |

Not validated: `az deployment group what-if`, which needs a subscription and resource group (that was option B, which wasn't chosen), and anything running in Azure.

## Architecture
```
Entra ID sign-in (Container Apps built-in auth, mandatory)
        │
  [cgdemo-ui]  Streamlit review UI   ── external ingress, scale 0–1
        │  internal HTTPS
  [cgdemo-api] FastAPI + harness     ── internal-only ingress, scale 0–1
        │  managed identity (DefaultAzureCredential, no API keys)
        ├── existing Foundry project: cg-large-model, cg-small-model; registered agents
        ├── Key Vault (RBAC): CG_DEV_AUTH_SECRET, Langfuse keys (Key Vault references)
        └── Log Analytics (30-day retention, daily ingestion cap)
Traces → existing Langfuse project (redacted)
```
- **Images:** GitHub Container Registry, which avoids an Azure Container Registry charge. Swap to ACR Basic if private images are required.
- **Region:** the same region as the Foundry project.

## Security
- **Identity:**
  - A user-assigned managed identity is the only credential.
  - It holds the **Key Vault Secrets User** role on the vault, plus **Azure AI User** on the existing Foundry project, granted in a runbook step because that project lives outside this template.
- **Secrets:** Key Vault references, resolved by the identity at runtime. The template, the parameter file and the images contain no secret values (`.dockerignore` excludes `.env`, `data/private`, keys and the PRD).
- **Authentication:**
  - The app's signed dev tokens refuse to start outside development or test (`DevTokenSigner`), so the hosted demo runs as `CG_ENVIRONMENT=development`.
  - That's acceptable **only** because Entra ID built-in authentication is mandatory in front of the UI and the API has no public ingress.
  - **A production deployment needs Entra ID authentication inside the app** (roles from the token, not a demo-user picker). That's an open gap and is not part of this proposal.
- **Bounded autonomy is unchanged:** no approval or remediation-execution tools; review state changes only through `POST /drafts/{id}/review` with segregation of duties.
- **Data:** synthetic only. The SQLite store is ephemeral (`/tmp`), so drafts are lost when a replica scales to zero. That's fine for a demo; persistence would need Azure Files or a database.
- **Foundry stored responses:** live agent runs store conversations in the Foundry project. This is acceptable with synthetic data, but the open decision on disabling stored responses applies before any real data is used.

## Cost estimate (assumptions, **prices not verified**)
Verify every line with the Azure Pricing Calculator before approval. Rough figures from general knowledge, not quotes:

| Item | Assumption | Expected monthly cost |
|---|---|---|
| Container Apps (Consumption, 2 apps, scale to zero) | Demo traffic of a few hours a month; the monthly free grant covers most of it | ~$0–5 |
| Log Analytics | Ingestion capped at 0.2 GB/day (≤ ~6 GB/month), 30-day retention | ~$0–15, bounded by the cap |
| Key Vault (standard) | A few thousand secret reads | < $1 |
| Managed identity, Entra ID built-in auth | — | $0 |
| Container registry | GHCR | $0 |
| **Infrastructure subtotal** | | **~$1–21** |
| Foundry inference (existing project) | The main variable cost. A full demo run is about 20 calls / 37k tokens (measured); price per token not verified | Depends on usage; keep per-run caps |
| Langfuse (existing project) | Existing plan | Existing |

**Cost guards:**
- scale to zero, with at most 1 replica
- the Log Analytics daily cap
- persisted per-run model budgets in code
- a recommended Azure budget alert at $40 on the resource group (runbook step 2)

## Runbook (for later; **do not run without approval**)
1. Review this document and confirm the prices. Choose the region, the resource group name and the image registry.
2. Create the resource group and a budget alert at $40/month on it.
3. Create an Entra ID app registration for built-in authentication. Note its client ID, and set the redirect URI after the first deploy.
4. Build and push the images: `docker build -f docker/api.Dockerfile -t ghcr.io/<owner>/complianceguard-api:<tag> .` (and the same for the UI), then `docker push …`.
5. Copy `infra/main.bicepparam`, fill in the placeholders (no secrets), then preview: `az deployment group what-if -g <rg> --template-file infra/main.bicep --parameters <your>.bicepparam`.
6. Deploy: `az deployment group create …` with the same arguments.
7. Set the Key Vault secret values yourself: `az keyvault secret set --vault-name <kv> --name cg-dev-auth-secret --value <generated>`, and the same for the Langfuse keys. Never commit or paste them into the repo.
8. Grant the identity access to the Foundry project: `az role assignment create --assignee <identityPrincipalId> --role "Azure AI User" --scope <foundry-project-resource-id>`.
9. Smoke test: sign in at `uiUrl`, run one scripted assessment, approve it as a different user (segregation of duties), and check the trace in Langfuse.
10. **Rollback or teardown:** redeploy the previous image tag, or remove everything with `az group delete -n <rg>`. Key Vault soft delete keeps the vault for 7 days, and purge protection prevents an early purge.
