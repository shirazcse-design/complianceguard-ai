import os
from dotenv import load_dotenv

load_dotenv()
os.environ["LANGFUSE_TRACING_ENVIRONMENT"] = "development"

from langfuse import get_client

langfuse = get_client()

if not langfuse.auth_check():
    raise SystemExit("Langfuse authentication failed.")

print("Langfuse authentication successful!")

with langfuse.start_as_current_observation(
    as_type="span",
    name="complianceguard-ai-smoke-test"
) as span:
    span.update(
        input={"task": "Connectivity test"},
        output={"status": "success"},
        metadata={
            "product": "ComplianceGuard AI",
            "phase": "setup",
            "execution_mode": "synthetic"
        }
    )

langfuse.flush()

print("Test trace submitted successfully!")
