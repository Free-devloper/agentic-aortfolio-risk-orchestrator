from __future__ import annotations

import os

import boto3


def resolve_secret_value(
    secret_value: str | None,
    secret_id: str | None,
    region_name: str,
) -> str | None:
    if secret_value:
        return secret_value
    if not secret_id:
        return None
    session_kwargs = {
        key: value
        for key, value in {
            "region_name": region_name,
            "profile_name": os.getenv("AWS_PROFILE") or None,
        }.items()
        if value
    }
    session = boto3.Session(**session_kwargs)
    client = session.client("secretsmanager")
    response = client.get_secret_value(SecretId=secret_id)
    return response.get("SecretString")
