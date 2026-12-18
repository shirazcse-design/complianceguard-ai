import os
import time

from dotenv import load_dotenv
from azure.ai.projects import AIProjectClient
from azure.identity import (
    DefaultAzureCredential,
    get_bearer_token_provider,
)
from openai import OpenAI

load_dotenv()

with DefaultAzureCredential() as credential:

    with AIProjectClient(
        endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
        credential=credential,
    ) as project:

        with project.get_openai_client() as client:

            for variable in [
                "FOUNDRY_SMALL_MODEL_DEPLOYMENT",
                "FOUNDRY_LARGE_MODEL_DEPLOYMENT",
            ]:
                model = os.environ[variable]
                start = time.perf_counter()

                response = client.responses.create(
                    model=model,
                    input="Reply only: ComplianceGuard AI ready.",
                    max_output_tokens=512,
                )

                elapsed = time.perf_counter() - start

                assert response.output_text, "Empty model response"

                print(f"\nModel: {model}")
                print(f"Response: {response.output_text}")
                print(f"Latency: {elapsed:.2f} seconds")
                print("Status: PASS")

    token_provider = get_bearer_token_provider(
        credential,
        "https://ai.azure.com/.default",
    )

    with OpenAI(
        base_url=os.environ["AZURE_OPENAI_ENDPOINT"],
        api_key=token_provider,
    ) as client:

        start = time.perf_counter()

        response = client.embeddings.create(
            model=os.environ["FOUNDRY_EMBEDDING_DEPLOYMENT"],
            input="Multi-factor authentication compliance control",
        )

        dimensions = len(response.data[0].embedding)

        assert dimensions > 0, "Empty embedding"

        print("\nEmbedding model: cg-embedding-model")
        print(f"Dimensions: {dimensions}")
        print(f"Latency: {time.perf_counter() - start:.2f} seconds")
        print("Status: PASS")

print("\nAll Foundry connectivity tests passed!")
