"""Open/update or close a tracking issue with the GitHub CLI (docs/PLAN.md §6 WP6, D-042).

    python3 tools/gh_issue.py open  --title "Import nieudany" --label import --body-file body.md
    python3 tools/gh_issue.py close --title "Import nieudany" --label import --body-file body.md

- open: if an open issue with this exact title and label exists, add a comment;
  otherwise create the issue (the label is created first if it does not exist).
  Never creates duplicates.
- close: comment on and close every open issue with this exact title and label;
  does nothing when there is none.

Needs `gh` with GH_TOKEN (issues: write) and GH_REPO=owner/name (set by the
workflow). GH_BIN overrides the executable (tests use a fake). Standard library only.
Exit code: 0 OK, 1 gh failed.
"""

import argparse
import json
import os
import subprocess
import sys

LABEL_COLOR = "B60205"
LABEL_DESCRIPTION = "Automatyczne zgłoszenia workflowu publikacji (import EIPA, świeżość danych)"
MAX_BODY = 60000  # GitHub limit is 65536 characters


class GhError(Exception):
    pass


def gh(*args, capture=False):
    command = [os.environ.get("GH_BIN", "gh"), *args]
    result = subprocess.run(command, check=False, text=True,
                            stdout=subprocess.PIPE if capture else None)
    if result.returncode != 0:
        raise GhError(f"gh {' '.join(args[:2])} zakończył się kodem {result.returncode}")
    return result.stdout if capture else None


def find_open(title, label):
    out = gh("issue", "list", "--state", "open", "--label", label, "--limit", "100",
             "--json", "number,title", capture=True)
    try:
        issues = json.loads(out or "[]")
    except ValueError as exc:
        raise GhError(f"niepoprawna odpowiedź gh issue list: {exc}") from exc
    return sorted(item["number"] for item in issues
                  if isinstance(item, dict) and item.get("title") == title and isinstance(item.get("number"), int))


def ensure_label(label):
    # --force: create or update, so an existing label is not an error.
    gh("label", "create", label, "--force", "--color", LABEL_COLOR, "--description", LABEL_DESCRIPTION)


def open_or_comment(title, label, body_file):
    numbers = find_open(title, label)
    if numbers:
        gh("issue", "comment", str(numbers[0]), "--body-file", body_file)
        print(f"gh_issue: dodano komentarz do #{numbers[0]} „{title}”")
        return
    ensure_label(label)
    gh("issue", "create", "--title", title, "--label", label, "--body-file", body_file)
    print(f"gh_issue: utworzono issue „{title}” z etykietą {label}")


def close_all(title, label, body_file):
    numbers = find_open(title, label)
    if not numbers:
        print(f"gh_issue: brak otwartych issues „{title}” — nic do zamknięcia")
        return
    for number in numbers:
        gh("issue", "comment", str(number), "--body-file", body_file)
        gh("issue", "close", str(number), "--reason", "completed")
        print(f"gh_issue: zamknięto #{number} „{title}”")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Otwiera/aktualizuje albo zamyka issue (gh CLI) bez duplikatów.")
    parser.add_argument("action", choices=["open", "close"])
    parser.add_argument("--title", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--body-file", required=True)
    args = parser.parse_args(argv)
    with open(args.body_file, encoding="utf-8") as handle:
        body = handle.read()
    if len(body) > MAX_BODY:
        with open(args.body_file, "w", encoding="utf-8") as handle:
            handle.write(body[:MAX_BODY] + "\n\n… (skrócono)\n")
    try:
        if args.action == "open":
            open_or_comment(args.title, args.label, args.body_file)
        else:
            close_all(args.title, args.label, args.body_file)
    except GhError as exc:
        print(f"gh_issue: BŁĄD: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
