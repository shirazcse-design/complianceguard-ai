"""Phase 1 Langfuse smoke trace: one synthetic UC1 case through the rules engine.

No model calls and no Foundry cost. Sends redacted spans to Langfuse Cloud using the
credentials in .env (values are never printed). Run manually:

    python scripts/phase1_trace_smoke.py
"""

import os

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "development")
os.environ.setdefault("OTEL_SERVICE_NAME", "complianceguard-ai")

from langfuse import get_client  # noqa: E402

from complianceguard.evals.dataset import (  # noqa: E402
    case_for,
    load_evidence,
    load_policy,
    load_scenarios,
)
from complianceguard.observability.tracing import LangfuseTracer  # noqa: E402
from complianceguard.rules.engine import RULES_VERSION, assess_case  # noqa: E402
from complianceguard.schemas.evaluation import DatasetSplit  # noqa: E402

client = get_client()
if not client.auth_check():
    raise SystemExit("Langfuse authentication failed.")

scenario = load_scenarios(split=DatasetSplit.DEVELOPMENT)[0]
evidence = load_evidence()
tracer = LangfuseTracer(
    client,
    base_metadata={
        "product": "ComplianceGuard AI",
        "phase": "phase-1",
        "execution_mode": "synthetic",
        "rules_version": RULES_VERSION,
    },
)
with tracer.span("uc1.phase1.smoke", input={"case_id": scenario.case_id}) as root:
    (evaluation,) = assess_case(
        case_for(scenario),
        [evidence[i] for i in scenario.evidence_ids],
        load_policy(),
        scenario.as_of,
        tracer,
    )
    root.update(output={"status": evaluation.finding.status.value})
tracer.flush()

print(f"Case: {scenario.case_id}")
print(f"Status: {evaluation.finding.status.value} ({evaluation.finding.sufficiency.level.value})")
print("Spans: uc1.phase1.smoke > uc1.rules.evaluate_control")
print("Trace submitted.")
