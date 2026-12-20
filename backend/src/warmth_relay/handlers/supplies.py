"""Domain Lambda entrypoint for collection point & inventory endpoints."""
from .router import lambda_handler as _router


def lambda_handler(event, context=None):
    return _router(event, context)
