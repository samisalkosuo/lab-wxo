"""Minimal WXO knowledge-base REST client for the citizen-qa write tool (standard library only).

Behaviour verified in the sub-task 2 and 5 spikes on a real instance:
  - PUT /{kb_id}/documents with a NEW file name returns 200 and the index rebuilds.
  - PUT with an existing file name returns HTTP 500, so the caller checks first.
  - GET /{kb_id} returns an empty documents list; GET /{kb_id}/status lists the files.

`http` is any callable (method, url, headers, body) -> (status, text), so tests need no network.
Nothing here prints or returns the API key or the token.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_IAM_URL = "https://iam.cloud.ibm.com/identity/token"
API_PATH = "/v1/orchestrate/knowledge-bases"


class KbError(Exception):
    """A step against the WXO API failed. The message is safe to show (no secrets)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def urllib_http(method: str, url: str, headers: dict, body: bytes | None, timeout: int = 40):
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https URLs from the connection
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        raise KbError("NETWORK", f"Could not reach the WXO API: {type(exc).__name__}.") from exc


def get_token(api_key: str, iam_url: str, http=urllib_http) -> str:
    body = urllib.parse.urlencode(
        {"grant_type": "urn:ibm:params:oauth:grant-type:apikey", "apikey": api_key}
    ).encode("utf-8")
    status, text = http("POST", iam_url or DEFAULT_IAM_URL, {
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, body)
    if status != 200:
        raise KbError("AUTH_FAILED", f"Token request failed (HTTP {status}). Check the cqa_kb_writer connection.")
    try:
        token = json.loads(text).get("access_token")
    except ValueError:
        token = None
    if not token:
        raise KbError("AUTH_FAILED", "Token response had no access_token.")
    return token


class KbClient:
    def __init__(self, base_url: str, token: str, http=urllib_http):
        self.api = base_url.rstrip("/") + API_PATH
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.http = http

    def _json(self, method: str, url: str, what: str):
        status, text = self.http(method, url, self.headers, None)
        if status != 200:
            raise KbError("API_ERROR", f"{what} failed (HTTP {status}).")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise KbError("API_ERROR", f"{what} returned something that is not JSON.") from exc

    def find_kb_id(self, name: str) -> str:
        data = self._json("GET", self.api, "Listing knowledge bases")
        items = data if isinstance(data, list) else data.get("knowledge_bases", [])
        match = [k for k in items if k.get("name") == name]
        if len(match) != 1:
            raise KbError("KB_NOT_FOUND", f"Knowledge base '{name}' was found {len(match)} time(s); expected exactly 1.")
        return match[0]["id"]

    def status(self, kb_id: str) -> dict:
        return self._json("GET", f"{self.api}/{kb_id}/status", "Reading knowledge base status")

    def file_names(self, kb_id: str) -> list[str]:
        docs = self.status(kb_id).get("documents") or []
        return [d.get("metadata", {}).get("original_file_name", "") for d in docs]

    def put_new_file(self, kb_id: str, file_name: str, text: str) -> None:
        """Upload one new document. The content type follows the extension (.csv or text)."""
        boundary = uuid.uuid4().hex
        content_type = "text/csv" if file_name.lower().endswith(".csv") else "text/plain"
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{file_name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + text.encode("utf-8") + f"\r\n--{boundary}--\r\n".encode("utf-8")
        headers = dict(self.headers, **{"Content-Type": f"multipart/form-data; boundary={boundary}"})
        status, _ = self.http("PUT", f"{self.api}/{kb_id}/documents", headers, body)
        if status != 200:
            raise KbError("WRITE_FAILED", f"Writing the document failed (HTTP {status}). Nothing was confirmed as stored.")

    def wait_ready(self, kb_id: str, seconds: int = 40, step: int = 5, sleep=time.sleep) -> str:
        """Poll until the index is ready or the time is up. Returns the last index status text."""
        last = "unknown"
        waited = 0
        while True:
            info = self.status(kb_id)
            last = str(info.get("built_in_index_status") or ("ready" if info.get("ready") else "unknown"))
            if last == "ready" or waited >= seconds:
                return last
            sleep(step)
            waited += step
