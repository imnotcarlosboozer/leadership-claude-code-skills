#!/usr/bin/env python3
"""
Quarterly Pipeline Report - API-First Approach

Fetches opportunities directly from Gong API by rep email and quarter.
Uses per-rep-quarter caching for fast repeated queries.

Usage:
    python quarterly_pipeline_api.py --rep "sean.adamski@astronomer.io" --quarter "Q1 2026"
    python quarterly_pipeline_api.py --rep "vishwa.srinivasan@astronomer.io" --quarter "Q2 2026" --refresh
"""

import json
import os
import sys
import time
import argparse
import requests
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from base64 import b64encode
from collections import defaultdict
from typing import Optional, Tuple, List, Dict

# Gong API setup
ACCESS_KEY = os.environ.get("GONG_ACCESS_KEY")
SECRET_KEY = os.environ.get("GONG_SECRET_KEY")
BASE_URL = "https://us-35700.api.gong.io/v2"

if not ACCESS_KEY or not SECRET_KEY:
    print("Error: GONG_ACCESS_KEY and GONG_SECRET_KEY required")
    sys.exit(1)

auth = b64encode(f"{ACCESS_KEY}:{SECRET_KEY}".encode()).decode()
HEADERS = {"Authorization": f"Basic {auth}", "Content-Type": "application/json"}
RATE_LIMIT = 0.35  # ~3 req/sec

# Paths
CACHE_DIR = Path.home() / "claude-work/gong-cache/quarterly"
OUTPUT_BASE = Path.home() / "Pipeline Reports"

# Rep email mapping
REP_EMAIL_MAP = {
    "vishwa": "vishwa.srinivasan@astronomer.io",
    "vishwa srinivasan": "vishwa.srinivasan@astronomer.io",
    "sean": "sean.adamski@astronomer.io",
    "sean adamski": "sean.adamski@astronomer.io",
    "thomas": "thomas.messana@astronomer.io",
    "thomas messana": "thomas.messana@astronomer.io",
}


def api_post(endpoint, body):
    """Make Gong API POST request with rate limiting."""
    time.sleep(RATE_LIMIT)
    resp = requests.post(f"{BASE_URL}{endpoint}", headers=HEADERS, json=body)
    resp.raise_for_status()
    return resp.json()


def normalize_rep_input(rep_input: str) -> str:
    """Convert rep name to email address."""
    rep_input = rep_input.strip().lower()

    # Already an email
    if "@" in rep_input:
        return rep_input.lower()

    # Check mapping
    if rep_input in REP_EMAIL_MAP:
        return REP_EMAIL_MAP[rep_input]

    # Auto-construct firstname.lastname@astronomer.io
    parts = rep_input.split()
    if parts:
        local_part = ".".join(parts)
        return f"{local_part}@astronomer.io"

    return rep_input


def parse_quarter_input(quarter_str: str) -> Tuple[int, int]:
    """Parse quarter string like 'Q1 2026' or 'Q1' into (quarter, year)."""
    parts = quarter_str.upper().strip().split()

    quarter = None
    year = datetime.now().year

    for part in parts:
        if part.startswith("Q") and len(part) == 2:
            try:
                quarter = int(part[1])
            except ValueError:
                pass
        elif part.isdigit() and len(part) == 4:
            year = int(part)

    if quarter is None:
        raise ValueError(f"Could not parse quarter from: {quarter_str}")

    if quarter not in [1, 2, 3, 4]:
        raise ValueError(f"Invalid quarter: {quarter}")

    return quarter, year


def get_fiscal_quarter_dates(quarter: int, year: int) -> Tuple[str, str]:
    """Get ISO date strings for fiscal quarter boundaries."""
    fiscal_quarters = {
        1: ("02-01", "04-30"),
        2: ("05-01", "07-31"),
        3: ("08-01", "10-31"),
        4: ("11-01", "01-31"),  # Crosses year boundary
    }

    start_month_day, end_month_day = fiscal_quarters[quarter]

    if quarter == 4:
        from_date = f"{year}-{start_month_day}T00:00:00Z"
        to_date = f"{year + 1}-{end_month_day}T23:59:59Z"
    else:
        from_date = f"{year}-{start_month_day}T00:00:00Z"
        to_date = f"{year}-{end_month_day}T23:59:59Z"

    return from_date, to_date


def get_cache_path(rep_email: str, quarter: int, year: int) -> Path:
    """Get cache file path for rep+quarter."""
    rep_name = rep_email.split("@")[0].replace(".", "_")
    cache_file = f"{rep_name}_q{quarter}_{year}.json"
    return CACHE_DIR / cache_file


def load_cache(cache_path: Path, max_age_hours: int = 24) -> Optional[dict]:
    """Load cached data if it exists and isn't too old."""
    if not cache_path.exists():
        return None

    # Check age
    age = datetime.now().timestamp() - cache_path.stat().st_mtime
    if age > max_age_hours * 3600:
        print(f"  Cache expired (age: {age/3600:.1f}h, max: {max_age_hours}h)")
        return None

    with open(cache_path) as f:
        data = json.load(f)

    print(f"  ✓ Loaded from cache: {cache_path.name}")
    print(f"    Cached: {data['metadata']['fetched_at'][:16]}")
    print(f"    Opportunities: {len(data['opportunities'])}")

    return data


def save_cache(cache_path: Path, data: dict):
    """Save data to cache."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"  ✓ Cached to: {cache_path.name}")


def fetch_calls_for_quarter(from_date: str, to_date: str, rep_email: str) -> List[dict]:
    """Fetch all calls in date range with parties + context, filtered by rep."""
    all_calls = []
    cursor = None
    page = 0

    print(f"Fetching calls from Gong API...")
    print(f"  Date range: {from_date[:10]} to {to_date[:10]}")
    print(f"  Rep filter: {rep_email}")

    while True:
        body = {
            "filter": {"fromDateTime": from_date, "toDateTime": to_date},
            "contentSelector": {
                "context": "Extended",
                "exposedFields": {
                    "parties": True,
                    "content": {"structure": False, "topics": False, "trackers": False},
                },
            },
        }
        if cursor:
            body["cursor"] = cursor

        data = api_post("/calls/extensive", body)
        batch = data.get("calls", [])

        # Filter by rep participation
        rep_calls = []
        for call in batch:
            parties = call.get("parties", [])
            if any(p.get("emailAddress") == rep_email for p in parties):
                rep_calls.append(call)

        all_calls.extend(rep_calls)

        page += 1
        print(f"  Page {page}: {len(rep_calls)}/{len(batch)} calls for this rep (total: {len(all_calls)})")

        cursor = data.get("records", {}).get("cursor")
        if not cursor:
            break

    return all_calls


def extract_opportunities_from_calls(calls: List[dict], quarter: int, year: int) -> Dict[str, dict]:
    """Extract opportunities from call context that close in the specified quarter."""
    opportunities = {}
    fiscal_start, fiscal_end = get_fiscal_quarter_dates(quarter, year)

    # Parse dates for comparison
    start_date = datetime.fromisoformat(fiscal_start.replace("Z", "+00:00")).date()
    end_date = datetime.fromisoformat(fiscal_end.replace("Z", "+00:00")).date()

    for call in calls:
        context = call.get("context", [])
        if not context:
            continue

        accounts = {}
        call_opportunities = []

        for ctx in context:
            if not isinstance(ctx, dict):
                continue

            objects = ctx.get("objects", [])
            for obj in objects:
                obj_type = obj.get("objectType")
                obj_id = obj.get("objectId")

                if not obj_type or not obj_id:
                    continue

                fields_dict = {}
                for field in obj.get("fields", []):
                    fields_dict[field["name"]] = field["value"]

                if obj_type == "Account":
                    account_name = fields_dict.get("Name")
                    if account_name:
                        accounts[obj_id] = account_name

                elif obj_type == "Opportunity":
                    # Parse close date
                    closedate_array = fields_dict.get("CloseDate")
                    if closedate_array and len(closedate_array) == 3:
                        try:
                            close_date = date(closedate_array[0], closedate_array[1], closedate_array[2])
                        except (ValueError, TypeError):
                            continue
                    else:
                        continue

                    # Check if in quarter
                    if not (start_date <= close_date <= end_date):
                        continue

                    opp_data = {
                        "id": obj_id,
                        "name": fields_dict.get("Name", "Unknown"),
                        "close_date": close_date.isoformat(),
                        "stage": fields_dict.get("StageName"),
                        "amount": fields_dict.get("Amount"),
                        "probability": fields_dict.get("Probability"),
                        "type": fields_dict.get("Type"),
                        "account_id": fields_dict.get("AccountId"),
                    }

                    call_opportunities.append(opp_data)

        # Link opportunities to accounts
        for opp_data in call_opportunities:
            opp_id = opp_data["id"]

            if opp_data.get("account_id") and opp_data["account_id"] in accounts:
                opp_data["account_name"] = accounts[opp_data["account_id"]]
            elif not opp_data.get("account_name"):
                # Fallback: parse account name from opportunity name
                # Format is typically "Account Name - S1" or "Account Name - Renewal..."
                opp_name = opp_data.get("name", "")
                if " - " in opp_name:
                    account_name = opp_name.split(" - ")[0].strip()
                    if account_name:
                        opp_data["account_name"] = account_name

            if opp_id not in opportunities:
                opportunities[opp_id] = opp_data
            elif not opportunities[opp_id].get("account_name") and opp_data.get("account_name"):
                opportunities[opp_id] = opp_data

    return opportunities


def fetch_transcript(call_id: str) -> Optional[str]:
    """Fetch transcript for a single call."""
    try:
        data = api_post(f"/calls/transcript", {"filter": {"callIds": [call_id]}})
        calls_transcripts = data.get("callTranscripts", [])
        if calls_transcripts:
            return calls_transcripts[0].get("transcript")
    except Exception as e:
        print(f"    Warning: Could not fetch transcript for {call_id}: {e}")
    return None


def format_transcript_with_speakers(call: dict) -> str:
    """Format call transcript with speaker information."""
    call_id = call.get("metaData", {}).get("id")
    if not call_id:
        return ""

    transcript_data = fetch_transcript(call_id)
    if not transcript_data:
        return ""

    # Build speaker map
    speaker_map = {}
    for party in call.get("parties", []):
        speaker_id = party.get("speakerId")
        if speaker_id:
            speaker_map[speaker_id] = {
                "name": party.get("name", "Unknown"),
                "email": party.get("emailAddress", ""),
                "affiliation": party.get("affiliation", ""),
            }

    # Format transcript - handle both list and dict formats
    lines = []
    transcript_list = transcript_data if isinstance(transcript_data, list) else transcript_data.get("transcript", [])

    for segment in transcript_list:
        if not isinstance(segment, dict):
            continue

        speaker_id = segment.get("speakerId")
        speaker_info = speaker_map.get(speaker_id, {})
        speaker_name = speaker_info.get("name", f"Speaker {speaker_id}")

        topic = segment.get("topic")
        if topic:
            lines.append(f"\n--- {topic} ---\n")

        for sentence in segment.get("sentences", []):
            lines.append(f"[{speaker_name}]: {sentence.get('text', '')}")

    return "\n".join(lines)


def save_account_transcripts(calls: List[dict], account_name: str, output_dir: Path, from_date: str, to_date: str):
    """Save Gong transcripts for a specific account."""
    if not account_name or account_name == "Unknown":
        return

    # Filter calls for this account - check both CRM context and opportunity names
    account_calls = []
    for call in calls:
        found = False
        context = call.get("context", [])

        for ctx in context:
            if not isinstance(ctx, dict):
                continue

            for obj in ctx.get("objects", []):
                obj_type = obj.get("objectType")

                # Check Account objects
                if obj_type == "Account":
                    for field in obj.get("fields", []):
                        if field.get("name") == "Name" and field.get("value") == account_name:
                            found = True
                            break

                # Check Opportunity objects (fallback - match account name in opp name)
                elif obj_type == "Opportunity":
                    for field in obj.get("fields", []):
                        if field.get("name") == "Name":
                            opp_name = field.get("value", "")
                            if opp_name.startswith(account_name + " - "):
                                found = True
                                break

                if found:
                    break
            if found:
                break

        if found:
            account_calls.append(call)

    if not account_calls:
        return

    print(f"  Fetching transcripts for {account_name}: {len(account_calls)} calls")

    # Generate transcript markdown
    lines = [
        f"# Gong Call Transcripts - {account_name}",
        "",
        f"**Date Range:** {from_date[:10]} to {to_date[:10]}",
        f"**Total Calls:** {len(account_calls)}",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "---",
        "",
    ]

    for call in sorted(account_calls, key=lambda x: x.get("metaData", {}).get("started", "")):
        meta = call.get("metaData", {})
        call_id = meta.get("id", "")
        title = meta.get("title", "Untitled")
        started = meta.get("started", "")[:10]
        duration = meta.get("duration", 0)
        url = meta.get("url", "")

        # Get participants
        parties = call.get("parties", [])
        external_parties = [p.get("name", "Unknown") for p in parties if p.get("affiliation", "").lower() == "external"]
        internal_parties = [p.get("name", "Unknown") for p in parties if p.get("affiliation", "").lower() == "internal"]

        lines.extend([
            f"## Call: {title}",
            "",
            f"**Date:** {started}",
            f"**Duration:** {duration // 60} minutes",
            f"**URL:** {url}",
            f"**External:** {', '.join(external_parties) if external_parties else 'Unknown'}",
            f"**Internal:** {', '.join(internal_parties) if internal_parties else 'Unknown'}",
            "",
            "### Transcript",
            "",
        ])

        # Fetch and format transcript
        transcript_text = format_transcript_with_speakers(call)
        if transcript_text:
            lines.append(transcript_text)
        else:
            lines.append("*Transcript not available*")

        lines.extend(["", "---", ""])

    # Save to file
    account_dir = output_dir / "Accounts" / account_name.replace("/", "_")
    account_dir.mkdir(parents=True, exist_ok=True)

    transcript_file = account_dir / "gong_transcripts.md"
    with open(transcript_file, "w") as f:
        f.write("\n".join(lines))

    print(f"    ✓ Saved transcripts to {transcript_file.relative_to(output_dir.parent.parent)}")


def generate_pipeline_report(opportunities: Dict, rep_email: str, quarter: int, year: int, output_dir: Path, calls: List[dict]):
    """Generate markdown pipeline report and account transcripts."""
    sorted_opps = sorted(
        opportunities.values(),
        key=lambda x: (
            datetime.fromisoformat(x["close_date"]) if x.get("close_date") else datetime.max,
            x.get("name", "")
        )
    )

    # Calculate totals
    total_amount = sum(opp.get("amount") or 0 for opp in sorted_opps)

    # Group by stage
    by_stage = defaultdict(lambda: {"count": 0, "amount": 0})
    for opp in sorted_opps:
        stage = opp.get("stage") or "Unknown"
        by_stage[stage]["count"] += 1
        by_stage[stage]["amount"] += opp.get("amount") or 0

    # Generate report
    rep_name = rep_email.split("@")[0].replace(".", " ").title()
    fiscal_start, fiscal_end = get_fiscal_quarter_dates(quarter, year)

    lines = [
        f"# Q{quarter} {year} Pipeline Report",
        "",
        f"**Rep:** {rep_email}",
        f"**Date Range:** {fiscal_start[:10]} to {fiscal_end[:10]}",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## Summary",
        "",
        f"**Total Opportunities:** {len(sorted_opps)}",
        f"**Total Pipeline Value:** ${total_amount:,.0f}",
        "",
        "### By Stage",
        "",
    ]

    for stage, data in sorted(by_stage.items(), key=lambda x: -x[1]["amount"]):
        lines.append(f"- **{stage}:** {data['count']} deals, ${data['amount']:,.0f}")

    lines.extend([
        "",
        "## Opportunities",
        "",
        "| Account | Opportunity | Close Date | Stage | Amount | Probability | Type | SF ID |",
        "|---------|-------------|------------|-------|--------|-------------|------|-------|",
    ])

    for opp in sorted_opps:
        account = opp.get("account_name") or "Unknown"
        name = opp.get("name") or "Unknown"
        close_date = opp.get("close_date", "")[:10] if opp.get("close_date") else "N/A"
        stage = opp.get("stage") or "Unknown"
        amount = f"${opp['amount']:,.0f}" if opp.get("amount") else "N/A"
        prob = f"{opp['probability']:.1f}%" if opp.get("probability") is not None else "N/A"
        opp_type = opp.get("type") or "Unknown"
        sf_id = opp.get("id", "")[-15:] if opp.get("id") else ""

        lines.append(f"| {account} | {name} | {close_date} | {stage} | {amount} | {prob} | {opp_type} | {sf_id} |")

    report_content = "\n".join(lines)

    # Save report
    output_file = output_dir / "Pipeline_Report.md"
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        f.write(report_content)

    print(f"\n✓ Pipeline report saved: {output_file}")

    # Generate transcripts for each unique account
    unique_accounts = set(opp.get("account_name") for opp in sorted_opps if opp.get("account_name") and opp.get("account_name") != "Unknown")

    if unique_accounts:
        print(f"\nGenerating Gong transcripts for {len(unique_accounts)} accounts...")
        from_date, to_date = get_fiscal_quarter_dates(quarter, year)

        for account_name in sorted(unique_accounts):
            save_account_transcripts(calls, account_name, output_dir, from_date, to_date)

    return output_file


def main():
    parser = argparse.ArgumentParser(description="Generate quarterly pipeline report via Gong API")
    parser.add_argument("--rep", required=True, help="Rep name or email")
    parser.add_argument("--quarter", required=True, help="Quarter string (e.g., 'Q1 2026', 'Q2')")
    parser.add_argument("--refresh", action="store_true", help="Force refresh from API (ignore cache)")
    parser.add_argument("--cache-hours", type=int, default=24, help="Cache expiry in hours (default: 24)")

    args = parser.parse_args()

    # Parse inputs
    print("Parsing inputs...")
    rep_email = normalize_rep_input(args.rep)
    quarter, year = parse_quarter_input(args.quarter)

    print(f"  Rep: {rep_email}")
    print(f"  Quarter: Q{quarter} {year} (Fiscal)")

    # Check cache
    cache_path = get_cache_path(rep_email, quarter, year)
    cached_data = None if args.refresh else load_cache(cache_path, args.cache_hours)

    if cached_data:
        opportunities = cached_data["opportunities"]
        calls = cached_data.get("calls", [])
    else:
        # Fetch from API
        from_date, to_date = get_fiscal_quarter_dates(quarter, year)
        calls = fetch_calls_for_quarter(from_date, to_date, rep_email)

        print(f"\n✓ Fetched {len(calls)} calls with rep participation")

        # Extract opportunities
        print(f"\nExtracting opportunities...")
        opportunities = extract_opportunities_from_calls(calls, quarter, year)

        print(f"  ✓ Found {len(opportunities)} unique opportunities")

        # Save to cache (including full calls for transcript generation)
        cache_data = {
            "metadata": {
                "rep_email": rep_email,
                "quarter": quarter,
                "year": year,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "total_calls": len(calls),
            },
            "opportunities": opportunities,
            "calls": calls,  # Store full call data for transcripts
        }
        save_cache(cache_path, cache_data)

    # Generate report
    print(f"\nGenerating pipeline report...")
    rep_name = rep_email.split("@")[0].replace(".", " ").title()
    output_dir = OUTPUT_BASE / rep_name / f"Q{quarter}_{year}"

    report_file = generate_pipeline_report(opportunities, rep_email, quarter, year, output_dir, calls)

    # Print summary
    total_amount = sum(opp.get("amount") or 0 for opp in opportunities.values())

    print(f"\n{'='*60}")
    print(f"✓ Q{quarter} {year} Pipeline Report Generated")
    print(f"{'='*60}")
    print(f"Rep: {rep_name}")
    print(f"Opportunities: {len(opportunities)}")
    print(f"Total Pipeline: ${total_amount:,.0f}")
    print(f"Location: {output_dir}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
