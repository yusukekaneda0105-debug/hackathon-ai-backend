import os
from dataclasses import dataclass
from functools import partial
from time import time
from typing import Annotated

import requests
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth import exceptions, jwt
from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_firebase_token

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class FirebaseUser:
    uid: str
    email: str | None
    display_name: str | None
    email_verified: bool = False


def require_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> FirebaseUser:
    if credentials is None:
        raise HTTPException(401, "Firebase ID token required", headers={"WWW-Authenticate": "Bearer"})

    project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
    if not project_id:
        raise HTTPException(503, "FIREBASE_PROJECT_ID is missing")

    invalid_token = HTTPException(
        401, "Invalid or expired Firebase ID token", headers={"WWW-Authenticate": "Bearer"}
    )
    try:
        header = jwt.decode_header(credentials.credentials)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
            raise invalid_token
        with requests.Session() as session:
            request = partial(Request(session=session), timeout=10)
            claims = verify_firebase_token(credentials.credentials, request, audience=project_id)
    except exceptions.TransportError as exc:
        raise HTTPException(503, "Firebase public keys are temporarily unavailable") from exc
    except (ValueError, TypeError, exceptions.GoogleAuthError) as exc:
        raise invalid_token from exc

    uid = claims.get("sub")
    auth_time = claims.get("auth_time")
    if (
        claims.get("iss") != f"https://securetoken.google.com/{project_id}"
        or not isinstance(uid, str)
        or not 1 <= len(uid) <= 128
        or type(auth_time) is not int
        or not 0 <= auth_time <= time()
    ):
        raise invalid_token

    email = claims.get("email")
    name = claims.get("name")
    return FirebaseUser(
        uid=uid,
        email=email if isinstance(email, str) and len(email) <= 320 else None,
        display_name=name if isinstance(name, str) and len(name) <= 255 else None,
        email_verified=claims.get("email_verified") is True,
    )
