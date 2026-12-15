"""Resolve the actual successful phase-one artifact from any workflow attempt."""

from __future__ import annotations

import json
import os
import re
import urllib.request


def select_artifact(artifacts: list[dict], repository: str, run_id: str) -> dict:
    prefix = f"regression-segment-1-{repository}-{run_id}-"
    candidates = []
    for item in artifacts:
        name = item.get("name")
        if item.get("expired") is True or not isinstance(name, str) or not name.startswith(prefix):
            continue
        suffix = name[len(prefix) :]
        if not re.fullmatch(r"[1-9][0-9]*", suffix):
            continue
        if type(item.get("id")) is not int or item["id"] <= 0:
            continue
        candidates.append((int(suffix), item))
    if not candidates:
        raise ValueError(f"no unexpired phase-one artifact found for {repository} in run {run_id}")
    highest = max(attempt for attempt, _ in candidates)
    selected = [item for attempt, item in candidates if attempt == highest]
    if len(selected) != 1:
        raise ValueError(f"ambiguous phase-one artifacts for {repository} at attempt {highest}")
    return selected[0]


def fetch_artifacts(repository: str, run_id: str, token: str) -> list[dict]:
    items = []
    for page in range(1, 11):
        url = (
            f"https://api.github.com/repos/{repository}/actions/runs/{run_id}/artifacts"
            f"?per_page=100&page={page}"
        )
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "tsao-acceptance-artifact-resolver",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
        page_items = payload.get("artifacts")
        if not isinstance(page_items, list):
            raise ValueError("GitHub artifact API returned an invalid response")
        items.extend(page_items)
        if len(page_items) < 100:
            return items
    raise ValueError("artifact listing exceeded the ten-page safety limit")


def main() -> int:
    repository = os.environ["GITHUB_REPOSITORY"]
    target = os.environ["TARGET_REPO"]
    run_id = os.environ["GITHUB_RUN_ID"]
    token = os.environ["GH_TOKEN"]
    artifact = select_artifact(fetch_artifacts(repository, run_id, token), target, run_id)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"artifact_id={artifact['id']}\n")
        output.write(f"artifact_name={artifact['name']}\n")
    print(f"Selected {artifact['name']} (artifact id {artifact['id']})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
