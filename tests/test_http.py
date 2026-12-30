import asyncio
import base64
import json
import os
import unittest
from unittest.mock import patch

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives import serialization

from dld_mcp.http import _create_auth, create_app


VALID_ENV = {
    "DLD_DATABASE_URL": "postgresql://reader:dummy@db.example.com:5432/postgres",
    "RENDER_EXTERNAL_URL": "https://dld-mcp.onrender.com",
    "DLD_SUPABASE_URL": "https://example.supabase.co",
    "DLD_MCP_ALLOWED_CLIENT_IDS": "codex-client",
}


class HostedMcpTests(unittest.TestCase):
    def test_tokens_must_target_this_mcp_resource(self):
        async def check():
            verifier = _create_auth(
                VALID_ENV["RENDER_EXTERNAL_URL"],
                VALID_ENV["DLD_SUPABASE_URL"],
                frozenset({"codex-client"}),
            ).token_verifier
            key = ec.generate_private_key(ec.SECP256R1())
            public_pem = key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
            )

            async def verification_key(_token):
                return public_pem

            verifier._get_verification_key = verification_key
            issuer = "https://example.supabase.co/auth/v1"

            def signed_token(audience, client_id="codex-client", issuer_override=None):
                claims = {
                    "iss": issuer_override or issuer, "sub": "test-user", "aud": audience,
                    "client_id": client_id,
                    "exp": 4102444800,
                }
                def encoded(value):
                    return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=")
                payload = encoded({"alg": "ES256", "typ": "JWT"}) + b"." + encoded(claims)
                r, s = decode_dss_signature(key.sign(payload, ec.ECDSA(hashes.SHA256())))
                signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
                return (payload + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode()

            self.assertIsNone(await verifier.verify_token(signed_token("authenticated")))
            self.assertIsNone(await verifier.verify_token(
                signed_token("https://other.example.com/mcp")))
            self.assertIsNone(await verifier.verify_token(signed_token(
                "https://dld-mcp.onrender.com/mcp", client_id="unknown-client")))
            self.assertIsNone(await verifier.verify_token(signed_token(
                "https://dld-mcp.onrender.com/mcp", issuer_override="https://other.example.com")))
            self.assertIsNotNone(await verifier.verify_token(
                signed_token("https://dld-mcp.onrender.com/mcp")))

        asyncio.run(check())

    def test_requires_database_and_oauth_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DLD_DATABASE_URL"):
                create_app()
        with patch.dict(os.environ, {"DLD_DATABASE_URL": VALID_ENV["DLD_DATABASE_URL"]},
                        clear=True):
            with self.assertRaisesRegex(RuntimeError, "DLD_MCP_BASE_URL"):
                create_app()
        with patch.dict(os.environ, {k: v for k, v in VALID_ENV.items()
                                      if k != "DLD_MCP_ALLOWED_CLIENT_IDS"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DLD_MCP_ALLOWED_CLIENT_IDS"):
                create_app()

    def test_rejects_non_https_public_url(self):
        with patch.dict(os.environ, {**VALID_ENV, "DLD_MCP_BASE_URL": "http://example.com"},
                        clear=True):
            with self.assertRaisesRegex(RuntimeError, "DLD_MCP_BASE_URL"):
                create_app()

    def test_health_and_unauthenticated_mcp_request(self):
        async def check():
            with patch.dict(os.environ, VALID_ENV, clear=True):
                app = create_app()
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=VALID_ENV["RENDER_EXTERNAL_URL"],
            ) as client:
                health = await client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json(), {"status": "ok"})
                response = await client.post("/mcp", json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                        "protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    }}, headers={"Accept": "application/json, text/event-stream"})
                self.assertEqual(response.status_code, 401)
                for method in ("resources/list", "prompts/list"):
                    response = await client.post("/mcp", json={
                        "jsonrpc": "2.0", "id": 2, "method": method,
                    }, headers={"Accept": "application/json, text/event-stream"})
                    self.assertEqual(response.status_code, 401)
        asyncio.run(check())
