"""Keep accepted jobs running and park the hosted database when Studio sleeps."""

from contextlib import contextmanager
from datetime import datetime, timezone
import logging
import os
import threading
import time

import httpx
from azure.core.exceptions import AzureError, HttpResponseError, ResourceExistsError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient
from azure.storage.queue import QueueClient


LOG = logging.getLogger(__name__)
MANAGEMENT = "https://management.azure.com"
DB_API = "2024-08-01"
APP_API = "2025-01-01"


def _identity():
    return ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID"))


def start_activity_watch(busy):
    """Publish short-lived queue signals only while the app has accepted work."""
    account = os.environ["PEAKCUT_AZURE_STORAGE_ACCOUNT"]
    queue = QueueClient(
        f"https://{account}.queue.core.windows.net", "studio-activity",
        credential=_identity(), connection_timeout=5, read_timeout=5, retry_total=1,
    )

    def run():
        while True:
            try:
                if busy():
                    queue.send_message("processing", time_to_live=90)
            except AzureError as error:
                LOG.warning("Could not refresh the Studio active-work signal (%s).", type(error).__name__)
            time.sleep(20)

    threading.Thread(target=run, name="studio-active-work", daemon=True).start()


def _marker(credential):
    account = os.environ["PEAKCUT_AZURE_STORAGE_ACCOUNT"]
    blob = BlobClient(
        f"https://{account}.blob.core.windows.net", "studio-runtime", "database",
        credential=credential, connection_timeout=5, read_timeout=5, retry_total=1,
    )
    try:
        blob.upload_blob(b"")
    except ResourceExistsError:
        pass
    return blob


@contextmanager
def _database_lock(blob, deadline):
    while True:
        try:
            lease = blob.acquire_lease(lease_duration=60)
            break
        except HttpResponseError as error:
            if error.status_code != 409 or time.monotonic() >= deadline:
                raise
            time.sleep(3)
    try:
        yield lease
    finally:
        lease.release()


def _management(credential, method, resource, api=DB_API):
    token = credential.get_token(f"{MANAGEMENT}/.default").token
    response = httpx.request(
        method, MANAGEMENT + resource, params={"api-version": api},
        headers={"Authorization": f"Bearer {token}"}, timeout=15,
    )
    response.raise_for_status()
    return response.json() if method == "GET" else None


def _db_state(credential, resource):
    return _management(credential, "GET", resource)["properties"]["state"]


def _wait_for_db(credential, resource, wanted, lease, deadline):
    while time.monotonic() < deadline:
        lease.renew()
        if _db_state(credential, resource) == wanted:
            return
        time.sleep(5)
    raise TimeoutError(f"PostgreSQL did not reach {wanted}.")


def wake_database():
    credential = _identity()
    resource = os.environ["PEAKCUT_AZURE_DB_ID"]
    deadline = time.monotonic() + 420
    blob = _marker(credential)
    with _database_lock(blob, deadline) as lease:
        # The marker protects a cold start while the replica count is still catching up.
        blob.set_blob_metadata({"boot": "requested"}, lease=lease)
        state = _db_state(credential, resource)
        if state == "Stopping":
            _wait_for_db(credential, resource, "Stopped", lease, deadline)
            state = "Stopped"
        if state == "Stopped":
            _management(credential, "POST", resource + "/start")
        _wait_for_db(credential, resource, "Ready", lease, deadline)
        blob.set_blob_metadata({"boot": "ready"}, lease=lease)


def _studio_asleep(credential):
    resource = os.environ["PEAKCUT_AZURE_APP_ID"]
    revisions = _management(credential, "GET", resource + "/revisions", APP_API)
    if revisions.get("nextLink"):
        return False
    values = [r["properties"] for r in revisions["value"]]
    active = [r for r in values if r["active"]]
    return bool(active) and not any(r.get("replicas", 0) for r in values) and all(
        r.get("replicas") == 0 and r.get("runningState") == "ScaledToZero"
        and any(c["name"] == "wake-database" for c in r.get("template", {}).get("initContainers", ()))
        for r in active
    )


def park_database():
    credential = _identity()
    resource = os.environ["PEAKCUT_AZURE_DB_ID"]
    deadline = time.monotonic() + 400
    blob = _marker(credential)
    try:
        with _database_lock(blob, time.monotonic()) as lease:
            since_boot = datetime.now(timezone.utc) - blob.get_blob_properties(lease=lease).last_modified
            if since_boot.total_seconds() < 300 or not _studio_asleep(credential):
                return
            lease.renew()
            if _db_state(credential, resource) != "Ready":
                return
            _management(credential, "POST", resource + "/stop")
            _wait_for_db(credential, resource, "Stopped", lease, deadline)
            print("PeakCutPro PostgreSQL stopped.", flush=True)
    except HttpResponseError as error:
        if error.status_code != 409:
            raise


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("wake", "park"))
    operation = parser.parse_args().operation
    (wake_database if operation == "wake" else park_database)()
