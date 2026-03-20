#!/usr/bin/env python3
"""
Thesis Driven → prospects.csv nightly sync.

Fetches all contacts from the Thesis Driven API and appends any new ones
to prospects.csv, skipping duplicates (by email or Unique ID).

Usage:
    python3 thesis_sync.py              # fetch all (empty search = all records)
    python3 thesis_sync.py --gp "Greystar"  # fetch specific company
    python3 thesis_sync.py --dry-run    # preview without writing
"""

import csv
import os
import sys
import json
import requests
from datetime import datetime

API_KEY = "zjgw526wsvce"
BASE_URL = "https://gp-api-18pk.onrender.com"
CSV_PATH = os.path.expanduser("~/.clawdbot/workspace/prospects.csv")

HEADERS = {"x-api-key": API_KEY}

CSV_FIELDS = [
    "first_name", "last_name", "email", "title", "company", "market",
    "linkedin_url", "units_managed", "units_owned", "website", "headcount",
    "tags", "themes", "office_address", "phone", "thesis_id",
    "status", "email_1_sent_at", "email_2_sent_at", "email_3_sent_at",
    "linkedin_connect_sent_at", "linkedin_accepted_at",
    "linkedin_dm1_sent_at", "linkedin_dm2_sent_at", "linkedin_dm3_sent_at",
    "replied_at", "notes"
]


def fetch_contacts(gp_name=""):
    """Fetch contacts from Thesis Driven API."""
    r = requests.get(f"{BASE_URL}/search-gp", params={"gp_name": gp_name}, headers=HEADERS)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict):
        return [data]
    return data


def load_existing_csv():
    """Load existing CSV, return (rows, existing_emails, existing_ids)."""
    if not os.path.exists(CSV_PATH):
        return [], set(), set()

    with open(CSV_PATH, newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    emails = {r.get("email", "").strip().lower() for r in rows if r.get("email")}
    ids = {r.get("thesis_id", "").strip() for r in rows if r.get("thesis_id")}
    return rows, emails, ids


def map_contact(contact):
    """Map Thesis Driven API response to CSV row."""
    return {
        "first_name": (contact.get("First Name") or "").strip(),
        "last_name": (contact.get("Last Name") or "").strip(),
        "email": (contact.get("Email") or "").strip().lower(),
        "title": (contact.get("Title") or "").strip(),
        "company": (contact.get("gp") or "").strip(),
        "market": (contact.get("Market") or "").strip(),
        "linkedin_url": (contact.get("Linkedin Profile") or "").strip(),
        "units_managed": (contact.get("Units managed") or "").strip(),
        "units_owned": (contact.get("Units owned") or "").strip(),
        "website": (contact.get("Website Link") or "").strip(),
        "headcount": (contact.get("Headcount") or "").strip(),
        "tags": (contact.get("Tag") or "").strip(),
        "themes": (contact.get("Themes") or "").strip(),
        "office_address": (contact.get("Office Address") or "").strip(),
        "phone": contact.get("Phone Number") or "",
        "thesis_id": (contact.get("Unique ID") or "").strip(),
        "status": "new",
        "email_1_sent_at": "",
        "email_2_sent_at": "",
        "email_3_sent_at": "",
        "linkedin_connect_sent_at": "",
        "linkedin_accepted_at": "",
        "linkedin_dm1_sent_at": "",
        "linkedin_dm2_sent_at": "",
        "linkedin_dm3_sent_at": "",
        "replied_at": "",
        "notes": "",
    }


def main():
    dry_run = "--dry-run" in sys.argv
    gp_name = ""
    if "--gp" in sys.argv:
        idx = sys.argv.index("--gp")
        gp_name = sys.argv[idx + 1]

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Thesis Driven sync starting...")
    if gp_name:
        print(f"  Filtering by GP: {gp_name}")

    # Fetch from API
    contacts = fetch_contacts(gp_name)
    print(f"  Fetched {len(contacts)} contacts from API")

    # Load existing CSV
    existing_rows, existing_emails, existing_ids = load_existing_csv()
    print(f"  Existing CSV: {len(existing_rows)} prospects")

    # Find new ones
    new_rows = []
    skipped = 0
    no_email = 0

    for contact in contacts:
        email = contact.get("Email", "").strip().lower()
        thesis_id = contact.get("Unique ID", "").strip()

        if not email:
            no_email += 1
            continue

        if email in existing_emails or thesis_id in existing_ids:
            skipped += 1
            continue

        row = map_contact(contact)
        new_rows.append(row)
        existing_emails.add(email)
        existing_ids.add(thesis_id)

    print(f"  New prospects: {len(new_rows)}")
    print(f"  Skipped (already exist): {skipped}")
    print(f"  Skipped (no email): {no_email}")

    if not new_rows:
        print("  Nothing to add.")
        return

    if dry_run:
        print("\n  DRY RUN — would add:")
        for r in new_rows:
            print(f"    {r['first_name']} {r['last_name']} | {r['email']} | {r['company']} | {r['units_managed']} units | {r['market'][:50]}")
        return

    # Write back to CSV
    all_rows = existing_rows + new_rows

    # Ensure all existing rows have the new fields
    for row in all_rows:
        for field in CSV_FIELDS:
            if field not in row:
                row[field] = ""

    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"\n  Done. CSV updated: {len(existing_rows)} → {len(all_rows)} prospects")
    print("  New prospects added:")
    for r in new_rows:
        print(f"    + {r['first_name']} {r['last_name']} | {r['email']} | {r['company']} | {r['units_managed']} units")


if __name__ == "__main__":
    main()
