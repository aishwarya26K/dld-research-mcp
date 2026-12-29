"""Supabase authenticated Streamable HTTP entrypoint for the hosted MCP server."""

import os
from urllib.parse import urlsplit

import uvicorn
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.auth.providers.supabase import SupabaseProvider
from starlette.responses import JSONResponse
from starlette.routing import Route

from .server import mcp


def _https_url(name: str, *, origin_only: bool = False, fallback: str = "") -> str:
    value = (os.environ.get(name) or fallback).strip().rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.fragment or (origin_only and (parsed.path or parsed.query))):
        raise RuntimeError(f"{name} must be a valid HTTPS URL")
    return value


async def health(_request):
    """Process liveness only; database connectivity is tested by MCP calls."""
    return JSONResponse({"status": "ok"})


class ApprovedClientVerifier(JWTVerifier):
    """Require a resource-bound token from an approved OAuth client."""

    def __init__(self, *, allowed_client_ids: frozenset[str], **kwargs):
        super().__init__(**kwargs)
        self.allowed_client_ids = allowed_client_ids

    async def verify_token(self, token):
        access = await super().verify_token(token)
        if access is None or access.claims.get("client_id") not in self.allowed_client_ids:
            return None
        return access


def _create_auth(public_url: str, project_url: str, client_ids: frozenset[str],
                 algorithm: str = "ES256") -> SupabaseProvider:
    """Configure Supabase discovery with strict resource and client binding."""
    verifier = ApprovedClientVerifier(
        allowed_client_ids=client_ids,
        jwks_uri=f"{project_url}/auth/v1/.well-known/jwks.json",
        issuer=f"{project_url}/auth/v1",
        audience=f"{public_url}/mcp",
        algorithm=algorithm,
    )
    return SupabaseProvider(
        project_url=project_url, base_url=public_url, token_verifier=verifier,
    )


def create_app():
    """Create a hosted app; refuse to start without auth and database settings."""
    if not os.environ.get("DLD_DATABASE_URL"):
        raise RuntimeError("DLD_DATABASE_URL is required")
    public_url = _https_url("DLD_MCP_BASE_URL", origin_only=True,
                            fallback=os.environ.get("RENDER_EXTERNAL_URL", ""))
    project_url = _https_url("DLD_SUPABASE_URL", origin_only=True)
    raw_ids = os.environ.get("DLD_MCP_ALLOWED_CLIENT_IDS", "")
    client_ids = frozenset(part.strip() for part in raw_ids.split(",") if part.strip())
    if not client_ids:
        raise RuntimeError("DLD_MCP_ALLOWED_CLIENT_IDS must contain an approved OAuth client ID")
    algorithm = os.environ.get("DLD_SUPABASE_JWT_ALGORITHM", "ES256").strip()
    if algorithm not in {"ES256", "RS256"}:
        raise RuntimeError("DLD_SUPABASE_JWT_ALGORITHM must be ES256 or RS256")
    auth = _create_auth(public_url, project_url, client_ids, algorithm)
    app = mcp.http_app(path="/mcp", stateless_http=True, auth=auth)
    app.routes.append(Route("/health", health, methods=["GET"]))
    return app


def main():
    port = int(os.environ.get("PORT", "10000"))
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT must be between 1 and 65535")
    uvicorn.run(create_app(), host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
