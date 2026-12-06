#!/usr/bin/env python3
"""Add missing reviewed Knowledge to an existing AnswerSet. Never replaces entries."""
import argparse
import getpass
import json
import re
import unicodedata
import urllib.request
import urllib.error
import uuid
from pathlib import Path

BASE = "https://lakeshark.dev/api/answers/v1/answer-sets/"
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def norm(text):
    return " ".join(TOKEN_RE.findall(unicodedata.normalize("NFKC", text).casefold().replace("’", "'")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answer_set_id", type=uuid.UUID)
    args = parser.parse_args()
    catalog = json.loads((Path(__file__).resolve().parents[1] / "seeds/world-events.json").read_text())
    token = getpass.getpass("Workspace management bearer token (not Question Key): ").strip()
    if not token or token.startswith("lsk_qk_"):
        raise SystemExit("A workspace token with Answers read/write access is required.")
    endpoint = BASE + str(args.answer_set_id)
    opener = urllib.request.build_opener(NoRedirect())

    def call(url, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(url, data=data, headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ATRIUM-Knowledge-Seed/1.0",
        })
        try:
            with opener.open(request, timeout=30) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            raise SystemExit("HTTP %s. No further writes attempted." % exc.code) from None

    detail = call(endpoint)
    name = detail["answer_set"]["name"]
    if name.casefold() not in ("frontier-world-events", "atrium-world-events"):
        raise SystemExit("Unexpected AnswerSet name; refusing to seed: " + name)
    configs = detail["configs"]
    if len(configs) != 1:
        raise SystemExit("Expected exactly one configuration.")
    existing = {norm(row["question"]): row for row in detail["known_answers"]}
    missing = []
    for row in catalog:
        old = existing.get(norm(row["question"]))
        if old is None:
            missing.append(row)
            continue
        try:
            equal = json.loads(old["answer"]) == row["answer"]
        except (ValueError, TypeError):
            equal = False
        if not equal:
            raise SystemExit("Existing conflicting Knowledge: " + row["question"])
    print("%s: %d existing matching seeds; %d missing." % (name, len(catalog)-len(missing), len(missing)))
    if not missing or input("Add missing reviewed Knowledge? Type YES: ") != "YES":
        return
    for row in missing:
        call(endpoint + "/known-answers", {
            "config_id": configs[0]["id"],
            "question": row["question"],
            "answer": json.dumps(row["answer"], separators=(",", ":")),
        })
        print("Added", row["id"])
    print("Verify source=known through the Question API.")


if __name__ == "__main__":
    main()
