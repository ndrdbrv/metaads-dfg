#!/usr/bin/env python3
"""Meta Ads Manager — Upload audiences and manage campaigns via Meta Marketing API.

Usage:
    python meta_ads.py upload-audience [--min-units N]
    python meta_ads.py create-campaign --name NAME --daily-budget AMOUNT
    python meta_ads.py update-audience
    python meta_ads.py list-campaigns
    python meta_ads.py status [--campaign-id ID]
"""

import csv
import hashlib
import json
import os
import sys
import time
import requests
from datetime import datetime

# ── Config ───────────────────────────────────────────────────────────────────
META_CONFIG = {
    "app_id": os.environ.get("META_APP_ID", ""),
    "ad_account_id": os.environ.get("META_AD_ACCOUNT_ID", ""),
    "page_id": os.environ.get("META_PAGE_ID", ""),
    "instagram_account_id": os.environ.get("META_INSTAGRAM_ACCOUNT_ID", ""),
    "access_token": os.environ.get("META_ACCESS_TOKEN", ""),
}

CSV_PATH = os.path.expanduser("~/.clawdbot/workspace/prospects.csv")
STATE_PATH = os.path.expanduser("~/.clawdbot/workspace/meta_ads_state.json")
API_VERSION = "v22.0"
BASE_URL = f"https://graph.facebook.com/{API_VERSION}"


# ── Helpers ──────────────────────────────────────────────────────────────────

def api_call(endpoint, params=None, method="GET", post_data=None):
    """Make a Meta Graph API call."""
    url = f"{BASE_URL}/{endpoint}"
    if params is None:
        params = {}
    params["access_token"] = META_CONFIG["access_token"]

    try:
        if method == "GET":
            resp = requests.get(url, params=params)
        else:
            data = dict(params)
            if post_data:
                data.update(post_data)
            resp = requests.post(url, data=data)

        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.HTTPError as e:
        try:
            error_json = resp.json()
            print(f"API Error: {error_json.get('error', {}).get('message', str(e))}")
        except (ValueError, AttributeError):
            print(f"API Error: {e}")
        return None


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            return json.load(f)
    return {}


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def hash_email(email):
    """SHA-256 hash an email for Meta Custom Audience."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def read_prospects(min_units=0):
    """Read prospects from CSV, optionally filtering by minimum units."""
    prospects = []
    with open(CSV_PATH, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = row.get("email", "").strip()
            if not email:
                continue

            units_str = row.get("units_managed", "0").strip()
            try:
                units = int(units_str.replace(",", "").replace("+", "").replace("-", "").replace(" ", "") or "0")
            except (ValueError, TypeError):
                units = 0

            prospects.append({
                "email": email,
                "email_hash": hash_email(email),
                "first_name": row.get("first_name", ""),
                "last_name": row.get("last_name", ""),
                "company": row.get("company", ""),
                "units_managed": units,
            })

    if min_units > 0:
        prospects = [p for p in prospects if p["units_managed"] >= min_units]

    return prospects


# ── Commands ─────────────────────────────────────────────────────────────────

def upload_audience(min_units=0):
    """Upload prospect emails as a Meta Custom Audience."""
    prospects = read_prospects(min_units=min_units)
    if not prospects:
        print("No prospects found matching criteria.")
        return None

    print(f"Found {len(prospects)} prospects" + (f" with {min_units}+ units" if min_units else ""))

    state = load_state()
    audience_id = state.get("custom_audience_id")

    if audience_id:
        print(f"Updating existing audience: {audience_id}")
    else:
        # Create new Custom Audience
        label = f"Prospects" + (f" ({min_units}+ units)" if min_units else "")
        result = api_call(
            f"{META_CONFIG['ad_account_id']}/customaudiences",
            method="POST",
            post_data={
                "name": label,
                "subtype": "CUSTOM",
                "description": f"Outreach prospects. {len(prospects)} contacts.",
                "customer_file_source": "USER_PROVIDED_ONLY",
            },
        )
        if not result:
            print("Failed to create audience.")
            return None

        audience_id = result["id"]
        state["custom_audience_id"] = audience_id
        save_state(state)
        print(f"Created audience: {audience_id}")

    # Upload hashed emails in batches
    email_hashes = [p["email_hash"] for p in prospects]
    batch_size = 500

    for i in range(0, len(email_hashes), batch_size):
        batch = email_hashes[i : i + batch_size]
        payload = json.dumps({"schema": ["EMAIL"], "data": [[h] for h in batch]})

        result = api_call(
            f"{audience_id}/users",
            method="POST",
            post_data={"payload": payload},
        )
        if result:
            added = result.get("num_received", len(batch))
            print(f"  Batch {i // batch_size + 1}: sent {added} emails")
        else:
            print(f"  Batch {i // batch_size + 1}: FAILED")

    print(f"\nDone! Audience '{audience_id}' updated with {len(email_hashes)} hashed emails.")
    print("Meta will match these to Facebook/Instagram profiles (can take up to 24h).")

    state["last_upload"] = datetime.now().isoformat()
    state["total_uploaded"] = len(email_hashes)
    state["min_units_filter"] = min_units
    save_state(state)
    return audience_id


def create_campaign(name, daily_budget_usd, objective="OUTCOME_LEADS"):
    """Create a campaign targeting the custom audience."""
    state = load_state()
    audience_id = state.get("custom_audience_id")
    if not audience_id:
        print("Error: No custom audience found. Run 'upload-audience' first.")
        return None

    # Create campaign (PAUSED so you can review)
    campaign = api_call(
        f"{META_CONFIG['ad_account_id']}/campaigns",
        method="POST",
        post_data={
            "name": name,
            "objective": objective,
            "status": "PAUSED",
            "special_ad_categories": "[]",
        },
    )
    if not campaign:
        return None
    campaign_id = campaign["id"]
    print(f"Created campaign: {campaign_id} (PAUSED)")

    # Create ad set targeting the custom audience
    daily_budget_cents = int(float(daily_budget_usd) * 100)
    adset = api_call(
        f"{META_CONFIG['ad_account_id']}/adsets",
        method="POST",
        post_data={
            "name": f"{name} - Custom Audience",
            "campaign_id": campaign_id,
            "daily_budget": str(daily_budget_cents),
            "billing_event": "IMPRESSIONS",
            "optimization_goal": "LEAD_GENERATION",
            "targeting": json.dumps({"custom_audiences": [{"id": audience_id}]}),
            "status": "PAUSED",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
        },
    )
    if not adset:
        print("Campaign created but ad set failed. Check Ads Manager.")
        return campaign_id
    adset_id = adset["id"]
    print(f"Created ad set: {adset_id}")

    # Save state
    state.setdefault("campaigns", []).append({
        "campaign_id": campaign_id,
        "adset_id": adset_id,
        "name": name,
        "created_at": datetime.now().isoformat(),
    })
    save_state(state)

    print(f"\nCampaign '{name}' created and PAUSED.")
    print("Next: add creatives in Ads Manager, then activate.")
    return campaign_id


def list_campaigns():
    """List all campaigns in the ad account."""
    result = api_call(
        f"{META_CONFIG['ad_account_id']}/campaigns",
        params={"fields": "id,name,status,objective,daily_budget"},
    )
    if not result:
        return

    campaigns = result.get("data", [])
    if not campaigns:
        print("No campaigns found.")
        return

    print(f"{'ID':<22} {'Status':<10} {'Objective':<20} {'Name'}")
    print("-" * 85)
    for c in campaigns:
        print(f"{c['id']:<22} {c.get('status', 'N/A'):<10} {c.get('objective', 'N/A'):<20} {c.get('name', 'N/A')}")


def campaign_status(campaign_id=None):
    """Get campaign performance stats."""
    state = load_state()

    if not campaign_id:
        campaigns = state.get("campaigns", [])
        if campaigns:
            campaign_id = campaigns[-1]["campaign_id"]
        else:
            print("No campaign ID provided or found in state. Use --campaign-id ID")
            return

    result = api_call(
        f"{campaign_id}/insights",
        params={
            "fields": "campaign_name,impressions,clicks,spend,actions,cost_per_action_type,cpc,cpm,ctr",
            "date_preset": "last_7d",
        },
    )
    if not result:
        return

    data = result.get("data", [])
    if not data:
        print("No data yet (campaign may be new or paused).")
        return

    for insight in data:
        print(f"Campaign: {insight.get('campaign_name', 'N/A')}")
        print(f"  Impressions: {insight.get('impressions', 0)}")
        print(f"  Clicks:      {insight.get('clicks', 0)}")
        print(f"  CTR:         {insight.get('ctr', 'N/A')}%")
        print(f"  CPC:         ${insight.get('cpc', 'N/A')}")
        print(f"  CPM:         ${insight.get('cpm', 'N/A')}")
        print(f"  Spend:       ${insight.get('spend', 'N/A')}")

        actions = insight.get("actions", [])
        for action in actions:
            print(f"  {action['action_type']}: {action['value']}")


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]

    if not META_CONFIG["access_token"]:
        print("Error: META_ACCESS_TOKEN not set.")
        print("Run: export META_ACCESS_TOKEN='your-token-here'")
        sys.exit(1)

    if command == "upload-audience":
        min_units = 0
        if "--min-units" in sys.argv:
            idx = sys.argv.index("--min-units")
            min_units = int(sys.argv[idx + 1])
        upload_audience(min_units=min_units)

    elif command == "create-campaign":
        name = "Prospect Targeting"
        budget = 20.0
        if "--name" in sys.argv:
            idx = sys.argv.index("--name")
            name = sys.argv[idx + 1]
        if "--daily-budget" in sys.argv:
            idx = sys.argv.index("--daily-budget")
            budget = float(sys.argv[idx + 1])
        create_campaign(name, budget)

    elif command == "list-campaigns":
        list_campaigns()

    elif command == "status":
        cid = None
        if "--campaign-id" in sys.argv:
            idx = sys.argv.index("--campaign-id")
            cid = sys.argv[idx + 1]
        campaign_status(cid)

    elif command == "update-audience":
        upload_audience()

    else:
        print(f"Unknown command: {command}")
        print(__doc__)
        sys.exit(1)
