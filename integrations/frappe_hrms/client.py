"""A tiny Frappe REST client using only the standard library.

Token auth (``api_key:api_secret``) against ``/api/resource`` and ``/api/method``.
Numbers come back as JSON floats; they are parsed as ``Decimal`` so money never touches ``float``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


class FrappeError(RuntimeError):
    """The server refused a request. ``message`` is the server's own explanation.

    ``status`` is the HTTP code: 4xx means HRMS validated and refused the input, 5xx means it crashed on it.
    """

    status: int = 0


def _loads(raw: bytes) -> Any:
    return json.loads(raw, parse_float=Decimal)


def _dumps(value: Any) -> str:
    def default(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            # JSON has one number type; Frappe expects numbers, not strings. Decimal -> float only
            # here, at the wire, where the shortest repr round-trips the decimal text exactly.
            return float(obj)
        raise TypeError(f"Not JSON serialisable: {obj!r}")

    return json.dumps(value, default=default)


@dataclass(frozen=True)
class FrappeClient:
    url: str
    api_key: str
    api_secret: str
    timeout: float = 60.0

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = _dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            self.url.rstrip("/") + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"token {self.api_key}:{self.api_secret}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return _loads(response.read())
        except urllib.error.HTTPError as exc:
            error = FrappeError(_explain(exc))
            error.status = exc.code
            raise error from None

    # --- documents -------------------------------------------------------------------------
    def get(self, doctype: str, name: str) -> dict[str, Any]:
        return self._request("GET", f"/api/resource/{_q(doctype)}/{_q(name)}")["data"]

    def get_list(
        self, doctype: str, filters: list[list[Any]] | None = None, fields: list[str] | None = None, limit: int = 0
    ) -> list[dict[str, Any]]:
        params = {
            "filters": _dumps(filters or []),
            "fields": _dumps(fields or ["name"]),
            "limit_page_length": str(limit),
        }
        return self._request("GET", f"/api/resource/{_q(doctype)}?{urllib.parse.urlencode(params)}")["data"]

    def exists(self, doctype: str, name: str) -> bool:
        return bool(self.get_list(doctype, [["name", "=", name]]))

    def insert(self, doc: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/resource/{_q(doc['doctype'])}", doc)["data"]

    def update(self, doctype: str, name: str, values: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/api/resource/{_q(doctype)}/{_q(name)}", values)["data"]

    def submit(self, doctype: str, name: str) -> dict[str, Any]:
        doc = self.get(doctype, name)
        return self.call("frappe.client.submit", doc=doc)

    def insert_and_submit(self, doc: dict[str, Any]) -> dict[str, Any]:
        created = self.insert(doc)
        return self.submit(created["doctype"], created["name"])

    # --- methods ---------------------------------------------------------------------------
    def cancel(self, doctype: str, name: str) -> Any:
        return self.call("frappe.client.cancel", doctype=doctype, name=name)

    def delete(self, doctype: str, name: str) -> Any:
        return self._request("DELETE", f"/api/resource/{_q(doctype)}/{_q(name)}")

    def call(self, method: str, **kwargs: Any) -> Any:
        return self._request("POST", f"/api/method/{method}", kwargs).get("message")

    def run_doc_method(self, doctype: str, name: str, method: str, **args: Any) -> Any:
        """Call a whitelisted method of a saved document, e.g. ShiftType.process_auto_attendance."""
        doc = self.get(doctype, name)
        return self._request("POST", "/api/method/run_doc_method", {"dt": doctype, "dn": doc["name"],
                                                                     "method": method, "args": _dumps(args)})


def _q(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def _explain(exc: urllib.error.HTTPError) -> str:
    raw = exc.read()
    try:
        payload = _loads(raw)
    except ValueError:
        return f"HTTP {exc.code}: {raw[:300]!r}"
    messages = []
    for item in json.loads(payload.get("_server_messages", "[]")) if "_server_messages" in payload else []:
        try:
            messages.append(json.loads(item).get("message", item))
        except ValueError:
            messages.append(item)
    detail = "; ".join(messages) or payload.get("exception") or payload.get("exc_type") or str(payload)[:300]
    return f"HTTP {exc.code}: {detail}"
