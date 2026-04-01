#!/usr/bin/env python3
"""Meta Ads Manager — Full campaign and audience management via Meta Marketing API.

Usage:
    python meta_ads.py status [--days 7] [--campaign-id ID]
    python meta_ads.py breakdown [--days 30] [--campaign-id ID]
    python meta_ads.py list-campaigns
    python meta_ads.py list-audiences
    python meta_ads.py upload-audience [--file PATH] [--name NAME] [--min-units N]
    python meta_ads.py update-audience
    python meta_ads.py create-lookalike --audience-id ID --country US [--ratio 0.01]
    python meta_ads.py add-audience --adset-id ID --audience-id ID
    python meta_ads.py set-budget --adset-id ID --daily AMOUNT [--cost-cap AMOUNT]
    python meta_ads.py set-placements --adset-id ID --keep "facebook_feed,instagram_feed,instagram_stories"
    python meta_ads.py pause-campaign --id ID
    python meta_ads.py create-campaign --name NAME --daily-budget AMOUNT
    python meta_ads.py calendly-report [--days 30]
    python meta_ads.py autosync [--target-cpl 15] [--max-daily 200] [--min-daily 20] [--dry-run]

Creative generation (separate script):
    python creative_gen.py extract-brand --file website.html [--url https://yoursite.com]
    python creative_gen.py create-creatives --prompt "carousel about X" [--slides 5] [--ratio 4:5]
    python creative_gen.py refine --slide slide_3.html --instruction "fix alignment"
"""

import csv
import hashlib
import json
import os
import sys
import requests
from datetime import datetime

# ── Config ───────────────────────────────────────────────────────────────────
META_CONFIG = {
    "ad_account_id": os.environ.get("META_AD_ACCOUNT_ID", ""),
    "page_id": os.environ.get("META_PAGE_ID", ""),
    "instagram_account_id": os.environ.get("META_INSTAGRAM_ACCOUNT_ID", ""),
    "access_token": os.environ.get("META_ACCESS_TOKEN", ""),
    "calendly_token": os.environ.get("CALENDLY_TOKEN", ""),
}

CSV_PATH = os.path.expanduser("~/.clawdbot/workspace/prospects.csv")
STATE_PATH = os.path.expanduser("~/.clawdbot/workspace/meta_ads_state.json")
API_VERSION = "v22.0"
BASE_URL = f"https://graph.facebook.com/{API_VERSION}"

PLACEMENT_MAP = {
    "facebook_feed":       ("facebook", "feed"),
    "facebook_reels":      ("facebook", "facebook_reels"),
    "instagram_feed":      ("instagram", "stream"),
    "instagram_stories":   ("instagram", "story"),
    "instagram_reels":     ("instagram", "instagram_reels"),
    "instream_video":      ("facebook", "instream_video"),
    "messenger_inbox":     ("messenger", "messenger_inbox"),
    "audience_network":    ("audience_network", "classic"),
}


# ── Helpers ──────────────────────────────────────────────────────────────────

def api_call(endpoint, params=None, method="GET", post_data=None):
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
    except requests.exceptions.HTTPError:
        try:
            err = resp.json().get("error", {})
            print(f"API Error: {err.get('message', resp.text)}")
        except Exception:
            print(f"API Error: {resp.text}")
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
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def get_arg(flag, default=None):
    if flag in sys.argv:
        idx = sys.argv.index(flag)
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
    return default


def leads_from_actions(actions):
    return int(next((a["value"] for a in actions if a["action_type"] == "lead"), 0))


# ── Commands ─────────────────────────────────────────────────────────────────

def status(campaign_id=None, days=7):
    """Show performance for all active campaigns."""
    account = META_CONFIG["ad_account_id"]

    if campaign_id:
        campaign_ids = [campaign_id]
    else:
        r = api_call(f"{account}/campaigns", params={"fields": "id,name,status", "limit": 50})
        if not r:
            return
        campaign_ids = [c["id"] for c in r.get("data", []) if c["status"] == "ACTIVE"]

    print(f"\nCampaign Performance — Last {days} days\n")
    print(f"{'Campaign':<40} {'Spend':>8} {'Leads':>6} {'CPL':>8} {'CTR':>7} {'CPC':>7} {'Impr':>8}")
    print("-" * 90)

    for cid in campaign_ids:
        r = api_call(f"{cid}/insights", params={
            "fields": "campaign_name,spend,impressions,clicks,ctr,cpc,actions",
            "date_preset": f"last_{days}d",
        })
        if not r or not r.get("data"):
            continue
        d = r["data"][0]
        spend = float(d.get("spend", 0))
        leads = leads_from_actions(d.get("actions", []))
        cpl = spend / leads if leads else 0
        ctr = float(d.get("ctr", 0))
        cpc = float(d.get("cpc", 0)) if d.get("cpc") else 0
        impressions = int(d.get("impressions", 0))
        name = d.get("campaign_name", cid)[:38]
        cpl_str = f"${cpl:.2f}" if leads else "-"
        print(f"{name:<40} ${spend:>7.2f} {leads:>6} {cpl_str:>8} {ctr:>6.2f}% ${cpc:>5.2f} {impressions:>8}")


def breakdown(campaign_id=None, days=30):
    """Full breakdown by placement, age/gender, country, week-on-week."""
    if not campaign_id:
        state = load_state()
        campaigns = state.get("campaigns", [])
        if campaigns:
            campaign_id = campaigns[-1]["campaign_id"]
        else:
            print("No campaign ID. Use --campaign-id ID")
            return

    preset = f"last_{days}d"

    # Placement
    r = api_call(f"{campaign_id}/insights", params={
        "fields": "spend,impressions,clicks,ctr,cpc,actions",
        "date_preset": preset,
        "breakdowns": "publisher_platform,platform_position",
    })
    print(f"\n=== PLACEMENT BREAKDOWN — Last {days} days ===")
    print(f"{'Placement':<45} {'Spend':>8} {'Leads':>6} {'CPL':>8} {'CTR':>7} {'CPC':>7} {'Impr':>8}")
    print("-" * 95)
    rows = []
    for d in (r or {}).get("data", []):
        placement = f"{d.get('publisher_platform')}/{d.get('platform_position')}"
        spend = float(d.get("spend", 0))
        leads = leads_from_actions(d.get("actions", []))
        cpl = spend / leads if leads else 0
        rows.append((placement, spend, leads, cpl, float(d.get("ctr", 0)), float(d.get("cpc", 0) or 0), int(d.get("impressions", 0))))
    for row in sorted(rows, key=lambda x: -x[2]):
        cpl_str = f"${row[3]:.2f}" if row[2] else "-"
        print(f"{row[0]:<45} ${row[1]:>7.2f} {row[2]:>6} {cpl_str:>8} {row[4]:>6.2f}% ${row[5]:>5.2f} {row[6]:>8}")

    # Age/Gender
    r2 = api_call(f"{campaign_id}/insights", params={
        "fields": "spend,clicks,actions",
        "date_preset": preset,
        "breakdowns": "age,gender",
    })
    print(f"\n=== AGE/GENDER BREAKDOWN — Last {days} days ===")
    print(f"{'Segment':<20} {'Spend':>8} {'Leads':>6} {'CPL':>8}")
    print("-" * 46)
    rows2 = []
    for d in (r2 or {}).get("data", []):
        spend = float(d.get("spend", 0))
        leads = leads_from_actions(d.get("actions", []))
        if spend > 0.5:
            rows2.append((f"{d['age']} {d['gender']}", spend, leads, spend/leads if leads else 999))
    for row in sorted(rows2, key=lambda x: -x[2]):
        cpl_str = f"${row[3]:.2f}" if row[2] else "-"
        print(f"{row[0]:<20} ${row[1]:>7.2f} {row[2]:>6} {cpl_str:>8}")

    # Country
    r3 = api_call(f"{campaign_id}/insights", params={
        "fields": "spend,clicks,actions",
        "date_preset": preset,
        "breakdowns": "country",
    })
    print(f"\n=== COUNTRY BREAKDOWN — Last {days} days ===")
    print(f"{'Country':<10} {'Spend':>8} {'Leads':>6} {'CPL':>8}")
    print("-" * 36)
    rows3 = []
    for d in (r3 or {}).get("data", []):
        spend = float(d.get("spend", 0))
        leads = leads_from_actions(d.get("actions", []))
        rows3.append((d["country"], spend, leads, spend/leads if leads else 999))
    for row in sorted(rows3, key=lambda x: -x[2]):
        cpl_str = f"${row[3]:.2f}" if row[2] else "-"
        print(f"{row[0]:<10} ${row[1]:>7.2f} {row[2]:>6} {cpl_str:>8}")

    # Week on week
    r4 = api_call(f"{campaign_id}/insights", params={
        "fields": "spend,impressions,clicks,actions",
        "date_preset": preset,
        "time_increment": 7,
    })
    print(f"\n=== WEEK ON WEEK — Last {days} days ===")
    print(f"{'Week':<24} {'Spend':>8} {'Leads':>6} {'CPL':>8} {'Clicks':>7}")
    print("-" * 58)
    for d in (r4 or {}).get("data", []):
        spend = float(d.get("spend", 0))
        leads = leads_from_actions(d.get("actions", []))
        cpl = spend/leads if leads else 0
        cpl_str = f"${cpl:.2f}" if leads else "-"
        week = f"{d['date_start']} → {d['date_stop']}"
        print(f"{week:<24} ${spend:>7.2f} {leads:>6} {cpl_str:>8} {d.get('clicks',0):>7}")


def list_campaigns():
    r = api_call(f"{META_CONFIG['ad_account_id']}/campaigns", params={
        "fields": "id,name,status,objective",
        "limit": 50,
    })
    if not r:
        return
    print(f"\n{'ID':<22} {'Status':<8} {'Objective':<20} Name")
    print("-" * 85)
    for c in r.get("data", []):
        print(f"{c['id']:<22} {c.get('status','?'):<8} {c.get('objective','?'):<20} {c.get('name','?')}")


def list_audiences():
    r = api_call(f"{META_CONFIG['ad_account_id']}/customaudiences", params={
        "fields": "id,name,subtype,approximate_count_upper_bound,operation_status",
        "limit": 50,
    })
    if not r:
        return
    print(f"\n{'ID':<22} {'Type':<12} {'Size':>10} {'Status':>8}  Name")
    print("-" * 90)
    for a in r.get("data", []):
        count = a.get("approximate_count_upper_bound", "?")
        count_str = f"{count:,}" if isinstance(count, int) else str(count)
        status_code = a.get("operation_status", {}).get("code", "?")
        print(f"{a['id']:<22} {a.get('subtype','?'):<12} {count_str:>10} {status_code:>8}  {a.get('name','?')}")


def upload_audience(file_path=None, name=None, min_units=0):
    file_path = file_path or CSV_PATH
    prospects = []
    with open(file_path) as f:
        for row in csv.DictReader(f):
            email = row.get("email", "").strip()
            if not email:
                continue
            units_str = row.get("units_managed", "0").strip()
            try:
                units = int(units_str.replace(",", "").replace("+", "").replace("-", "").replace(" ", "") or "0")
            except (ValueError, TypeError):
                units = 0
            if min_units > 0 and units < min_units:
                continue
            prospects.append({"email": email, "email_hash": hash_email(email)})

    if not prospects:
        print("No prospects found.")
        return None

    print(f"Found {len(prospects)} prospects")
    state = load_state()
    audience_id = state.get("custom_audience_id")

    if not audience_id:
        label = name or ("Prospects" + (f" ({min_units}+ units)" if min_units else ""))
        result = api_call(
            f"{META_CONFIG['ad_account_id']}/customaudiences",
            method="POST",
            post_data={
                "name": label,
                "subtype": "CUSTOM",
                "description": f"{len(prospects)} contacts.",
                "customer_file_source": "USER_PROVIDED_ONLY",
            },
        )
        if not result:
            return None
        audience_id = result["id"]
        state["custom_audience_id"] = audience_id
        save_state(state)
        print(f"Created audience: {audience_id}")
    else:
        print(f"Updating existing audience: {audience_id}")

    for i in range(0, len(prospects), 500):
        batch = [p["email_hash"] for p in prospects[i:i+500]]
        payload = json.dumps({"schema": ["EMAIL"], "data": [[h] for h in batch]})
        result = api_call(f"{audience_id}/users", method="POST", post_data={"payload": payload})
        if result:
            print(f"  Batch {i//500 + 1}: {result.get('num_received', len(batch))} uploaded")
        else:
            print(f"  Batch {i//500 + 1}: FAILED")

    state["last_upload"] = datetime.now().isoformat()
    state["total_uploaded"] = len(prospects)
    save_state(state)
    print(f"\nDone. Audience {audience_id} updated with {len(prospects)} emails.")
    return audience_id


def create_lookalike(audience_id, country, ratio=0.01):
    result = api_call(
        f"{META_CONFIG['ad_account_id']}/customaudiences",
        method="POST",
        post_data={
            "name": f"Lookalike ({country}, {int(ratio*100)}%) - from {audience_id}",
            "subtype": "LOOKALIKE",
            "origin_audience_id": audience_id,
            "lookalike_spec": json.dumps({
                "type": "similarity",
                "starting_ratio": 0,
                "ratio": ratio,
                "country": country,
            }),
        },
    )
    if result:
        print(f"Created lookalike: {result['id']} ({country}, {int(ratio*100)}%)")
    return result


def add_audience(adset_id, audience_id):
    r = api_call(adset_id, params={"fields": "targeting"})
    if not r:
        return
    targeting = r.get("targeting", {})
    audiences = targeting.get("custom_audiences", [])
    if any(a["id"] == audience_id for a in audiences):
        print(f"Audience {audience_id} already in ad set.")
        return
    audiences.append({"id": audience_id})
    targeting["custom_audiences"] = audiences
    result = api_call(adset_id, method="POST", post_data={"targeting": json.dumps(targeting)})
    if result:
        print(f"Added audience {audience_id} to ad set {adset_id}")


def set_budget(adset_id, daily_usd, cost_cap_usd=None):
    post_data = {"daily_budget": str(int(float(daily_usd) * 100))}
    if cost_cap_usd:
        post_data["bid_amount"] = str(int(float(cost_cap_usd) * 100))
    result = api_call(adset_id, method="POST", post_data=post_data)
    if result:
        cap_str = f", cost cap ${cost_cap_usd}" if cost_cap_usd else ""
        print(f"Budget updated: ${daily_usd}/day{cap_str}")


def set_placements(adset_id, keep_placements):
    """Lock ad set to specific placements. keep_placements is comma-separated list."""
    r = api_call(adset_id, params={"fields": "targeting"})
    if not r:
        return
    targeting = r.get("targeting", {})

    keep = [p.strip() for p in keep_placements.split(",")]

    fb_positions = []
    ig_positions = []
    publishers = set()

    for placement in keep:
        if placement not in PLACEMENT_MAP:
            print(f"Unknown placement: {placement}. Valid: {', '.join(PLACEMENT_MAP.keys())}")
            return
        platform, position = PLACEMENT_MAP[placement]
        publishers.add(platform)
        if platform == "facebook":
            fb_positions.append(position)
        elif platform == "instagram":
            ig_positions.append(position)

    targeting["publisher_platforms"] = list(publishers)
    if fb_positions:
        targeting["facebook_positions"] = fb_positions
    if ig_positions:
        targeting["instagram_positions"] = ig_positions

    result = api_call(adset_id, method="POST", post_data={"targeting": json.dumps(targeting)})
    if result:
        print(f"Placements updated. Now running on: {', '.join(keep)}")


def pause_campaign(campaign_id):
    result = api_call(campaign_id, method="POST", post_data={"status": "PAUSED"})
    if result:
        print(f"Campaign {campaign_id} paused.")


def create_campaign(name, daily_budget_usd, objective="OUTCOME_LEADS"):
    state = load_state()
    audience_id = state.get("custom_audience_id")
    if not audience_id:
        print("No audience found. Run 'upload-audience' first.")
        return None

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

    adset = api_call(
        f"{META_CONFIG['ad_account_id']}/adsets",
        method="POST",
        post_data={
            "name": f"{name} - Audience",
            "campaign_id": campaign_id,
            "daily_budget": str(int(float(daily_budget_usd) * 100)),
            "billing_event": "IMPRESSIONS",
            "optimization_goal": "LEAD_GENERATION",
            "targeting": json.dumps({"custom_audiences": [{"id": audience_id}]}),
            "status": "PAUSED",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
        },
    )
    if not adset:
        print("Campaign created but ad set failed.")
        return campaign_id

    state.setdefault("campaigns", []).append({
        "campaign_id": campaign_id,
        "adset_id": adset["id"],
        "name": name,
        "created_at": datetime.now().isoformat(),
    })
    save_state(state)
    print(f"Created ad set: {adset['id']}")
    print(f"\nCampaign '{name}' ready. Add creatives in Ads Manager then activate.")
    return campaign_id


def calendly_report(days=30):
    """Pull Calendly bookings, match UTM campaign IDs to Meta campaigns, show cost per booked call."""
    token = META_CONFIG["calendly_token"]
    if not token:
        print("Error: CALENDLY_TOKEN not set. Run: export CALENDLY_TOKEN='your-token'")
        return

    headers = {"Authorization": f"Bearer {token}"}

    # Get user URI
    me = requests.get("https://api.calendly.com/users/me", headers=headers).json()
    if "resource" not in me:
        print(f"Calendly auth failed: {me}")
        return
    user_uri = me["resource"]["uri"]

    # Date range
    from datetime import timedelta
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")
    until = datetime.now().strftime("%Y-%m-%dT23:59:59Z")

    # Fetch events
    events = []
    url = "https://api.calendly.com/scheduled_events"
    params = {"user": user_uri, "min_start_time": since, "max_start_time": until,
              "count": 100, "status": "active"}
    while url:
        r = requests.get(url, headers=headers, params=params)
        data = r.json()
        events.extend(data.get("collection", []))
        url = data.get("pagination", {}).get("next_page")
        params = {}

    if not events:
        print(f"No bookings in the last {days} days.")
        return

    # Fetch invitee UTM data
    bookings = []
    for event in events:
        event_uuid = event["uri"].split("/")[-1]
        inv_r = requests.get(
            f"https://api.calendly.com/scheduled_events/{event_uuid}/invitees",
            headers=headers
        )
        for inv in inv_r.json().get("collection", []):
            tracking = inv.get("tracking", {})
            bookings.append({
                "date": event["start_time"][:10],
                "name": inv.get("name", "?"),
                "email": inv.get("email", "?"),
                "utm_source": tracking.get("utm_source", ""),
                "utm_campaign": tracking.get("utm_campaign", ""),
            })

    # Get Meta campaign names for any campaign IDs found
    campaign_ids = {b["utm_campaign"] for b in bookings if b["utm_campaign"]}
    campaign_names = {}
    for cid in campaign_ids:
        r = api_call(cid, params={"fields": "name"})
        if r:
            campaign_names[cid] = r.get("name", cid)

    # Get Meta spend per campaign for the same period
    spend_by_campaign = {}
    r = requests.get(
        f"{BASE_URL}/{META_CONFIG['ad_account_id']}/insights",
        params={
            "fields": "campaign_id,campaign_name,spend",
            "time_range": json.dumps({"since": since[:10], "until": until[:10]}),
            "level": "campaign",
            "access_token": META_CONFIG["access_token"],
        }
    ).json()
    for row in r.get("data", []):
        spend_by_campaign[row["campaign_id"]] = {
            "name": row["campaign_name"],
            "spend": float(row.get("spend", 0)),
        }

    # Tally bookings per campaign
    from collections import Counter
    booking_counts = Counter(b["utm_campaign"] or "organic/direct" for b in bookings)

    print(f"\n=== CALENDLY REPORT — Last {days} days ===\n")
    print(f"Total bookings: {len(bookings)}\n")

    print(f"{'Source/Campaign':<45} {'Bookings':>8} {'Spend':>9} {'Cost/Call':>10}")
    print("-" * 76)

    for campaign_key, count in booking_counts.most_common():
        if campaign_key == "organic/direct":
            print(f"{'organic / direct':<45} {count:>8} {'—':>9} {'—':>10}")
        else:
            name = campaign_names.get(campaign_key, campaign_key)[:43]
            spend_info = spend_by_campaign.get(campaign_key, {})
            spend = spend_info.get("spend", 0)
            cpc = spend / count if count else 0
            spend_str = f"£{spend:.2f}"
            cpc_str = f"£{cpc:.2f}"
            print(f"{name:<45} {count:>8} {spend_str:>9} {cpc_str:>10}")

    print(f"\n--- All bookings ---")
    print(f"{'Date':<12} {'Name':<28} {'Email':<35} {'Source':<6} {'Campaign'}")
    print("-" * 110)
    for b in sorted(bookings, key=lambda x: x["date"]):
        src = b["utm_source"] or "direct"
        camp_name = campaign_names.get(b["utm_campaign"], b["utm_campaign"] or "—")[:30]
        print(f"{b['date']:<12} {b['name'][:27]:<28} {b['email'][:34]:<35} {src[:5]:<6} {camp_name}")


def autosync(target_cpl=15.0, max_daily=200.0, min_daily=20.0, dry_run=False):
    """Auto-adjust budgets based on CPL performance over last 3 days."""
    account = META_CONFIG["ad_account_id"]

    # Get all active ad sets with budgets
    r = api_call(f"{account}/adsets", params={
        "fields": "id,name,status,daily_budget,bid_amount,bid_strategy,campaign_id",
        "limit": 50,
    })
    if not r:
        return

    adsets = [a for a in r.get("data", []) if a.get("status") == "ACTIVE" and a.get("daily_budget")]

    print(f"\n=== AUTOSYNC — Target CPL: £{target_cpl} | Budget range: £{min_daily}–£{max_daily}/day ===")
    print(f"{'Ad Set':<40} {'Current':>9} {'3d CPL':>8} {'Action':<30} {'New Budget':>10}")
    print("-" * 105)

    for adset in adsets:
        adset_id = adset["id"]
        name = adset["name"][:38]
        current_budget = float(adset["daily_budget"]) / 100

        # Get CPL over last 3 days
        ins = api_call(f"{adset_id}/insights", params={
            "fields": "spend,actions",
            "date_preset": "last_3d",
        })
        if not ins or not ins.get("data"):
            print(f"{name:<40} £{current_budget:>7.2f} {'no data':>8} {'—':<30} {'—':>10}")
            continue

        d = ins["data"][0]
        spend_3d = float(d.get("spend", 0))
        leads_3d = leads_from_actions(d.get("actions", []))
        cpl = spend_3d / leads_3d if leads_3d else None

        if cpl is None:
            cpl_str = "no leads"
            action = "no data — skip"
            new_budget = current_budget
        elif cpl < target_cpl * 0.8:
            # Performing well — increase 20%, stay within max
            new_budget = min(current_budget * 1.2, max_daily)
            action = f"CPL £{cpl:.2f} < £{target_cpl*0.8:.0f} — increase 20%"
        elif cpl > target_cpl * 1.67:
            # Very expensive — pause
            new_budget = 0
            action = f"CPL £{cpl:.2f} > £{target_cpl*1.67:.0f} — PAUSE"
        elif cpl > target_cpl * 1.2:
            # Getting pricey — decrease 20%, stay above min
            new_budget = max(current_budget * 0.8, min_daily)
            action = f"CPL £{cpl:.2f} > £{target_cpl*1.2:.0f} — decrease 20%"
        else:
            # Within range — leave it
            new_budget = current_budget
            action = f"CPL £{cpl:.2f} — on target, no change"
            cpl_str = f"£{cpl:.2f}"
            print(f"{name:<40} £{current_budget:>7.2f} {cpl_str:>8} {action:<30} {'—':>10}")
            continue

        cpl_str = f"£{cpl:.2f}" if cpl is not None else "no leads"
        new_str = "PAUSE" if new_budget == 0 else f"£{new_budget:.2f}"
        print(f"{name:<40} £{current_budget:>7.2f} {cpl_str:>8} {action:<30} {new_str:>10}")

        if not dry_run:
            if new_budget == 0:
                # Pause the campaign
                pause_campaign(adset["campaign_id"])
            elif new_budget != current_budget:
                set_budget(adset_id, new_budget)

    if dry_run:
        print("\n[DRY RUN] No changes made. Remove --dry-run to apply.")
    else:
        print("\nDone. Changes applied.")


# ── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]

    if not META_CONFIG["access_token"]:
        print("Error: META_ACCESS_TOKEN not set. Run: export META_ACCESS_TOKEN='your-token'")
        sys.exit(1)

    if not META_CONFIG["ad_account_id"]:
        print("Error: META_AD_ACCOUNT_ID not set. Run: export META_AD_ACCOUNT_ID='act_XXXXX'")
        sys.exit(1)

    if command == "status":
        status(
            campaign_id=get_arg("--campaign-id"),
            days=int(get_arg("--days", 7)),
        )

    elif command == "breakdown":
        breakdown(
            campaign_id=get_arg("--campaign-id"),
            days=int(get_arg("--days", 30)),
        )

    elif command == "list-campaigns":
        list_campaigns()

    elif command == "list-audiences":
        list_audiences()

    elif command in ("upload-audience", "update-audience"):
        upload_audience(
            file_path=get_arg("--file"),
            name=get_arg("--name"),
            min_units=int(get_arg("--min-units", 0)),
        )

    elif command == "create-lookalike":
        audience_id = get_arg("--audience-id")
        country = get_arg("--country", "US")
        ratio = float(get_arg("--ratio", 0.01))
        if not audience_id:
            print("Usage: create-lookalike --audience-id ID --country US --ratio 0.01")
            sys.exit(1)
        create_lookalike(audience_id, country, ratio)

    elif command == "add-audience":
        adset_id = get_arg("--adset-id")
        audience_id = get_arg("--audience-id")
        if not adset_id or not audience_id:
            print("Usage: add-audience --adset-id ID --audience-id ID")
            sys.exit(1)
        add_audience(adset_id, audience_id)

    elif command == "set-budget":
        adset_id = get_arg("--adset-id")
        daily = get_arg("--daily")
        if not adset_id or not daily:
            print("Usage: set-budget --adset-id ID --daily 150 [--cost-cap 20]")
            sys.exit(1)
        set_budget(adset_id, daily, get_arg("--cost-cap"))

    elif command == "set-placements":
        adset_id = get_arg("--adset-id")
        keep = get_arg("--keep")
        if not adset_id or not keep:
            print("Usage: set-placements --adset-id ID --keep 'facebook_feed,instagram_feed,instagram_stories'")
            print(f"Valid placements: {', '.join(PLACEMENT_MAP.keys())}")
            sys.exit(1)
        set_placements(adset_id, keep)

    elif command == "pause-campaign":
        cid = get_arg("--id")
        if not cid:
            print("Usage: pause-campaign --id CAMPAIGN_ID")
            sys.exit(1)
        pause_campaign(cid)

    elif command == "create-campaign":
        name = get_arg("--name", "Prospect Targeting")
        budget = get_arg("--daily-budget", 20.0)
        create_campaign(name, budget)

    elif command == "calendly-report":
        calendly_report(days=int(get_arg("--days", 30)))

    elif command == "autosync":
        autosync(
            target_cpl=float(get_arg("--target-cpl", 15)),
            max_daily=float(get_arg("--max-daily", 200)),
            min_daily=float(get_arg("--min-daily", 20)),
            dry_run="--dry-run" in sys.argv,
        )

    else:
        print(f"Unknown command: {command}")
        print(__doc__)
        sys.exit(1)
