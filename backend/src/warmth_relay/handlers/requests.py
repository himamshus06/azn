"""Domain Lambda entrypoint for shelter & request endpoints."""
from .router import lambda_handler as _router


def lambda_handler(event, context=None):
    return _router(event, context)
