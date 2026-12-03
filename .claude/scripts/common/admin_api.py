"""Shared HTTP JSON helpers and base Sunrei Admin API client (stdlib only)."""

import copy
import hashlib
import http.client
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from common.sops import admin_token, jwt_is_usable

LOCAL_SERVER = "http://localhost:3030"
PROD_SERVER = "https://sunrei-api.yongseongkimm.com"
UA = "sunrei-ingest/1.0"


def server_url(prod=False):
    return PROD_SERVER if prod else LOCAL_SERVER


def http_json(method, url, headers=None, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": UA}
    if data is not None:
        h["Content-Type"] = "application/json"
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, (json.loads(raw) if raw else None)
        except Exception:
            return e.code, {"raw": raw.decode("utf-8", "replace")}
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        return 0, {"error": str(e)}


def admin_api(method, path, token, body=None, prod=False):
    return http_json(
        method,
        server_url(prod) + path,
        headers={"Authorization": f"Bearer {token}"},
        body=body,
    )


class CollectionApiError(RuntimeError):
    def __init__(self, method, path, status, body):
        super().__init__(f"{method} {path} failed (HTTP {status}): {str(body)[:500]}")
        self.status = status
        self.body = body


def json_string(value):
    return None if value is None else json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def workflow_write_key(body, document_field, marker, ignored_fields=()):
    """Hash request content, including JSON documents rather than their formatting."""
    content = copy.deepcopy(body)
    for field in ignored_fields:
        content.pop(field, None)
    for field in ("params", "payload", "rawOutput"):
        if isinstance(content.get(field), str):
            content[field] = json.loads(content[field])
    if isinstance(content.get(document_field), dict):
        content[document_field].pop(marker, None)
    encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def marker_document(value, field):
    if value is None:
        return {}
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError(f"Resumable writes require {field} to contain a JSON object")
    return copy.deepcopy(value)


class AdminApiClient:
    """Base client for /admin/* collection APIs with thread-safe token refresh and resumable POSTs."""

    def __init__(self, base_url=None, token_provider=admin_token, resume_writes=False):
        self.base_url = (base_url or os.environ.get("SUNREI_API_URL") or PROD_SERVER).rstrip("/")
        self.token_provider = token_provider
        self.token = None
        self.resume_writes = resume_writes
        self._token_lock = threading.Lock()

    def _token(self):
        with self._token_lock:
            if not self.token or not jwt_is_usable(self.token, minimum_seconds=300):
                self.token = self.token_provider()
                if not self.token:
                    raise RuntimeError("Could not resolve an admin API token")
            return self.token

    def request(self, method, path, body=None, query=None, timeout=120):
        if query:
            filtered = {key: value for key, value in query.items() if value is not None}
            if filtered:
                path = f"{path}?{urllib.parse.urlencode(filtered)}"
        status, response = http_json(
            method,
            self.base_url + path,
            headers={"Authorization": f"Bearer {self._token()}"},
            body=body,
            timeout=timeout,
        )
        if not 200 <= status < 300:
            raise CollectionApiError(method, path, status, response)
        return response

    def _paged(self, path, query=None):
        items, next_token = [], None
        base_query = dict(query or {})
        while True:
            page = self.request("GET", path, query={**base_query, "size": 100, "nextToken": next_token})
            items.extend(page["data"])
            next_token = page.get("nextToken")
            if not next_token:
                return items

    def _optional(self, path):
        try:
            return self.request("GET", path)
        except CollectionApiError as error:
            if error.status == 404:
                return None
            raise

    def _stored_write(self, fetch_detail, resource_label, collection, document_field, marker, key):
        """Verify stored server state before or after a resumable POST.

        A failed or malformed verification must propagate rather than silently
        authorizing a duplicate POST.
        """
        detail = fetch_detail()
        if not isinstance(detail, dict) or not isinstance(detail.get(collection), list):
            raise RuntimeError(f"Cannot verify stored {collection}: invalid {resource_label} detail response")
        for record in detail[collection]:
            if not isinstance(record, dict):
                raise RuntimeError(f"Cannot verify stored {collection}: invalid record")
            document = record.get(document_field)
            if isinstance(document, str):
                try:
                    document = json.loads(document)
                except ValueError as error:
                    raise RuntimeError(f"Cannot verify stored {collection}: invalid {document_field} JSON") from error
            if not isinstance(document, dict) or document.get(marker) != key:
                continue
            if collection == "runs" and record.get("status") != "SUCCEEDED":
                continue
            if not record.get("id"):
                raise RuntimeError(f"Cannot verify stored {collection}: matching record has no ID")
            return record
        return None

    def _resumable_post(self, fetch_detail, resource_label, path, body, collection, document_field, marker, key):
        existing = self._stored_write(fetch_detail, resource_label, collection, document_field, marker, key)
        if existing is not None:
            return existing
        try:
            return self.request("POST", path, body)
        except RuntimeError:
            # A lost response can follow a committed transaction. Reconcile
            # with a fresh GET; never retry the uncertain mutation here.
            existing = self._stored_write(fetch_detail, resource_label, collection, document_field, marker, key)
            if existing is not None:
                return existing
            raise

    def _resumable_create_text(self, fetch_detail, resource_label, path, body, params):
        if not self.resume_writes:
            return self.request("POST", path, body)
        settings = marker_document(params, "params")
        settings.pop("workflowWriteKey", None)
        body["params"] = json_string(settings)
        key = workflow_write_key(body, "params", "workflowWriteKey")
        settings["workflowWriteKey"] = key
        body["params"] = json_string(settings)
        return self._resumable_post(fetch_detail, resource_label, path, body, "texts", "params", "workflowWriteKey", key)

    def _resumable_create_extraction_run(self, fetch_detail, resource_label, path, body, ignored_fields):
        if not self.resume_writes or body.get("status") != "SUCCEEDED":
            return self.request("POST", path, body)
        body = copy.deepcopy(body)
        output = marker_document(body.get("rawOutput"), "rawOutput")
        output.pop("_workflowWriteKey", None)
        body["rawOutput"] = json_string(output)
        key = workflow_write_key(body, "rawOutput", "_workflowWriteKey", ignored_fields)
        output["_workflowWriteKey"] = key
        body["rawOutput"] = json_string(output)
        return self._resumable_post(fetch_detail, resource_label, path, body, "runs", "rawOutput", "_workflowWriteKey", key)
