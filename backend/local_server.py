"""Local development HTTP server wrapping the exact AWS Lambda router.

Runs against the local SQLite-backed transactional adapter when AWS credentials
are unavailable (STORAGE_BACKEND=local), or against real DynamoDB / DynamoDB
Local when STORAGE_BACKEND=dynamodb.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response

# Ensure backend/src is importable when invoked directly
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("CORS_ALLOWED_ORIGIN", "*")

from warmth_relay.handlers.router import lambda_handler  # noqa: E402

app = FastAPI(title="Warmth Relay Local API")


@app.api_route(
    "/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def proxy_to_lambda(request: Request, full_path: str) -> Response:
    body_bytes = await request.body()
    event = {
        "version": "2.0",
        "rawPath": f"/{full_path}" if full_path else "/",
        "requestContext": {
            "http": {
                "method": request.method,
                "path": f"/{full_path}" if full_path else "/",
            }
        },
        "queryStringParameters": dict(request.query_params),
        "headers": dict(request.headers),
        "body": body_bytes.decode("utf-8") if body_bytes else "",
        "isBase64Encoded": False,
    }
    result = lambda_handler(event, None)
    return Response(
        content=result.get("body", ""),
        status_code=result.get("statusCode", 200),
        headers=result.get("headers", {}),
        media_type="application/json",
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("local_server:app", host="127.0.0.1", port=port, reload=True)
