"""Thin JSON-RPC adapter for Odoo external API.

This is the ONLY module in the codebase allowed to know about Odoo's
JSON-RPC wire format. Everything above this layer (sync service, use cases,
API) talks in plain Python dicts/lists, so swapping this adapter for a
direct-Postgres or REST adapter later does not touch business logic.
"""

from typing import Any

import httpx

from app.core.config import get_settings


class OdooError(RuntimeError):
    pass


class OdooClient:
    def __init__(self, url: str | None = None, db: str | None = None, login: str | None = None, api_key: str | None = None):
        settings = get_settings()
        self.url = (url or settings.odoo_url).rstrip("/")
        self.db = db or settings.odoo_db
        self.login = login or settings.odoo_login
        self.api_key = api_key or settings.odoo_api_key
        self._uid: int | None = None

    def _call(self, service: str, method: str, args: list[Any]) -> Any:
        response = httpx.post(
            f"{self.url}/jsonrpc",
            json={"jsonrpc": "2.0", "method": "call", "params": {"service": service, "method": method, "args": args}},
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            data = payload["error"].get("data", {})
            raise OdooError(data.get("message") or payload["error"].get("message") or "Odoo RPC error")
        return payload["result"]

    def authenticate(self) -> int:
        if self._uid is None:
            uid = self._call("common", "authenticate", [self.db, self.login, self.api_key, {}])
            if not uid:
                raise OdooError("Odoo authentication failed: check ODOO_LOGIN / ODOO_API_KEY")
            self._uid = uid
        return self._uid

    def execute_kw(self, model: str, method: str, args: list[Any], kwargs: dict[str, Any] | None = None) -> Any:
        uid = self.authenticate()
        return self._call("object", "execute_kw", [self.db, uid, self.api_key, model, method, args, kwargs or {}])

    def search_read(
        self,
        model: str,
        domain: list[Any],
        fields: list[str],
        offset: int = 0,
        limit: int = 0,
        order: str | None = None,
    ) -> list[dict[str, Any]]:
        kwargs: dict[str, Any] = {"fields": fields, "offset": offset}
        if limit:
            kwargs["limit"] = limit
        if order:
            kwargs["order"] = order
        return self.execute_kw(model, "search_read", [domain], kwargs)

    def search_count(self, model: str, domain: list[Any]) -> int:
        return self.execute_kw(model, "search_count", [domain])

    def iter_all(self, model: str, domain: list[Any], fields: list[str], batch_size: int = 500, order: str | None = None):
        """Yield records in batches to avoid huge single JSON-RPC payloads."""
        offset = 0
        while True:
            batch = self.search_read(model, domain, fields, offset=offset, limit=batch_size, order=order)
            if not batch:
                return
            yield batch
            if len(batch) < batch_size:
                return
            offset += batch_size
