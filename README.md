# Head of Growth

AI-powered outreach automation system that handles cold email, LinkedIn outreach, and Meta ads — all driven by a single CSV of prospects.

Built on [OpenClaw](https://openclaw.ai) — runs locally on macOS as a background service with browser automation.

## What It Does

| Channel | Automation |
|---------|-----------|
| **Cold Email** | 200 emails/day across 4 batches of 50, personalized with name/title/company/market |
| **Email Follow-ups** | 3-stage sequence (Day 1, Day 4, Day 10) |
| **LinkedIn Connect** | 17 personalized connection requests/day with custom notes |
| **LinkedIn DMs** | 3-stage DM sequence to accepted connections |
| **LinkedIn Monitoring** | Accept checks 4x/day with Telegram notifications |
| **Meta Ads** | Custom audience from CSV, campaign management via API |
| **Daily Report** | End-of-day summary delivered to your chat |

Everything runs on a cron schedule (weekdays, your timezone) and updates the CSV after each action.

## Architecture

```
prospects.csv (single source of truth)
    │
    ├── OpenClaw Cron Jobs (9 automated jobs)
    │   ├── email-outreach-1..4  → Gmail via browser
    │   ├── email-followup       → Gmail via browser
    │   ├── linkedin-connect     → LinkedIn via browser
    │   ├── linkedin-dm          → LinkedIn via browser
    │   ├── linkedin-accept-check → LinkedIn via browser → Telegram
    │   └── daily-report         → CSV analysis
    │
    └── Meta Ads (scripts)
        ├── Custom audience upload (hashed emails)
        └── Campaign management via Marketing API
```

## Prerequisites

- macOS (OpenClaw runs as a LaunchAgent)
- [OpenClaw](https://openclaw.ai) installed and configured
- Python 3.10+
- Node.js 22+ (for OpenClaw CLI)
- Gmail account (logged in via OpenClaw browser)
- LinkedIn account (logged in via OpenClaw browser)
- Meta Business account with ad access (optional, for ads)

## Quick Start

### 1. Install OpenClaw

Follow the [OpenClaw docs](https://docs.openclaw.ai) to install and configure:

```bash
# Install
brew install openclaw

# Configure (interactive wizard)
openclaw configure
```

### 2. Clone This Repo

```bash
git clone https://github.com/YOUR_USERNAME/headofgrowth.git
```

### 3. Set Up Environment

```bash
cp .env.example .env
# Edit .env with your values
```

### 4. Prepare Your Prospects CSV

Create `prospects.csv` in your OpenClaw workspace (`~/.clawdbot/workspace/`):

```csv
first_name,last_name,title,email,phone,linkedin_url,company,website,market,units_managed,units_owned,theme,status,email_1_sent_at,email_2_sent_at,email_3_sent_at,linkedin_connect_sent_at,linkedin_dm1_sent_at,linkedin_dm2_sent_at,linkedin_dm3_sent_at,linkedin_accepted_at,replied_at,notes
John,Smith,CEO,john@example.com,,https://linkedin.com/in/johnsmith,Acme Corp,https://acme.com,New York,500,,Multifamily,new,,,,,,,,,,
```

- `status` starts as `new` — the system updates it as outreach progresses
- All `_sent_at` and `_at` fields start empty — filled automatically
- Only `first_name`, `email`, `company`, and `market` are required

### 5. Copy Scripts to Workspace

```bash
cp scripts/*.py ~/.clawdbot/workspace/
```

### 6. Customize Cron Jobs

Edit `cron/jobs.example.json`:
- Replace `{YOUR_NAME}` with your first name
- Replace `{YOUR_COMPANY}` with your company name
- Replace `{YOUR_TITLE}` with your title
- Replace `{YOUR_CALENDLY}` with your Calendly link
- Replace `{YOUR_WEBSITE}` with your website
- Replace `{YOUR_PITCH}` with your one-liner pitch
- Replace `{YOUR_GMAIL}` with your Gmail address
- Adjust timezone in all schedule blocks

Then load the jobs:

```bash
# Load each job via CLI
openclaw cron add --name "email-outreach-1" --cron "30 9 * * 1-5" --tz "Europe/London" \
  --session isolated --announce --timeout-seconds 7200 \
  --message "$(cat cron/email-outreach.txt)"
```

Or copy the JSON directly to `~/.openclaw/cron/jobs.json`.

### 7. Set Up Meta Ads (Optional)

```bash
export META_ACCESS_TOKEN="your-token-here"
python3 scripts/meta_ads.py upload-audience
python3 scripts/meta_ads.py create-campaign --name "My Campaign" --daily-budget 20
```

## Daily Schedule

Default schedule (London time, weekdays):

| Time | Job | Description |
|------|-----|-------------|
| 09:00 | linkedin-accept-check | Check for new accepts → Telegram |
| 09:30 | email-outreach-1 | Send 50 cold emails |
| 11:00 | linkedin-connect | Send 17 connection requests |
| 11:30 | email-outreach-2 | Send 50 cold emails |
| 12:00 | linkedin-accept-check | Check again → Telegram |
| 13:00 | linkedin-dm | DM accepted connections |
| 14:00 | email-followup | Follow-up emails (Day 4 + Day 10) |
| 14:30 | email-outreach-3 | Send 50 cold emails |
| 15:00 | linkedin-accept-check | Check again → Telegram |
| 16:30 | email-outreach-4 | Send 50 cold emails |
| 17:00 | daily-report | Full daily summary |
| 18:00 | linkedin-accept-check | Final check → Telegram |

## CSV Status Flow

```
new → linkedin_connect_sent → linkedin_accepted → (DMs follow)
new → email_1_sent → email_2_sent → email_3_sent
```

When a prospect replies, manually set `replied_at` to stop all follow-ups.

## Customization

### Email Templates

Edit the message templates in `cron/jobs.example.json`. Each job's `payload.message` contains the full agent instructions including email body templates.

### LinkedIn Messages

Same — edit the templates in the linkedin-connect and linkedin-dm job messages.

### Batch Sizes

- Email batches: change "up to 50" in each email job
- LinkedIn connects: change "up to 17" in linkedin-connect job
- Follow-ups: change "up to 30" / "up to 20" in email-followup job

### Timing

Change the cron expressions. Format: `minute hour * * day-of-week`
- `30 9 * * 1-5` = 09:30, Monday-Friday
- `0 9,12,15,18 * * 1-5` = 09:00, 12:00, 15:00, 18:00, Mon-Fri

## Files

| File | Purpose |
|------|---------|
| `scripts/update_prospect.py` | Updates prospect status in CSV (used by all cron agents) |
| `scripts/meta_ads.py` | Meta Marketing API — audiences, campaigns, creatives |
| `cron/jobs.example.json` | Template cron job definitions for OpenClaw |
| `workspace/` | OpenClaw workspace configuration files |
| `prospects_template.csv` | CSV template with all required columns |

## Safety Notes

- The system waits between actions (10-20 seconds) to avoid rate limits
- If LinkedIn shows a CAPTCHA or warning, the agent stops and reports
- If Gmail shows a sending limit, the agent stops and reports
- All jobs are sandboxed to `~/.clawdbot/workspace/` — agents cannot access other files
- Prospect data (CSV) stays local — only hashed emails go to Meta

## License

MIT
