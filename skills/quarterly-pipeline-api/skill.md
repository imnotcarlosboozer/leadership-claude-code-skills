# Quarterly Pipeline Report (API-Based)

Generate a quarterly pipeline report by fetching opportunities directly from Gong API with full call transcripts for gap analysis.

## Trigger

Use this skill when the user asks for:
- "quarterly pipeline for [full name] and [email]"
- "Q1 pipeline for [name], [email]"
- "Generate pipeline report for [rep name], [email], [quarter]"
- "/quarterly-pipeline-api [name], [email], [quarter]"

## Required Parameters

**CRITICAL:** This skill REQUIRES ALL THREE parameters. Do NOT proceed without them.

1. **Full Name** - Rep's full name (e.g., "Sean Adamski", "Vishwa Srinivasan", "Thomas Messana")
2. **Email** - Rep's email address (must contain "@astronomer.io")
3. **Quarter** - Quarter string (e.g., "Q1 2026", "Q2", "Q1")

## Validation Rules

Before executing, verify:
- ✅ Full name provided (first + last name, at minimum)
- ✅ Email provided and contains "@astronomer.io"
- ✅ Quarter specified

**If ANY parameter is missing:**
1. **Ask the user** for the missing information
2. **Do NOT guess** or auto-fill from context
3. **Do NOT proceed** until all parameters are confirmed

## Valid Request Examples

✅ "Generate Q1 2026 pipeline for Sean Adamski, sean.adamski@astronomer.io"
✅ "/quarterly-pipeline-api Vishwa Srinivasan, vishwa.srinivasan@astronomer.io, Q2 2026"
✅ "Show me Thomas Messana's Q1 pipeline, thomas.messana@astronomer.io"

## Invalid Request Examples (Must Ask for Clarification)

❌ "Generate pipeline for Sean" → Missing email
❌ "Q1 report for sean.adamski@astronomer.io" → Missing full name
❌ "Pipeline for Vishwa Q1" → Missing email
❌ "Sean's pipeline" → Missing email AND quarter

## Execution

Once you have **all three required parameters**, run:

```bash
python3 /Users/vishwasrinivasan/Scripts/quarterly_pipeline_api.py \
  --rep "{email}" \
  --quarter "{quarter}"
```

### Optional Flags

- `--refresh` - Force refresh from API (ignore cache, fetch latest data)
- `--cache-hours N` - Cache expiry in hours (default: 24)

### Example Execution

```bash
python3 /Users/vishwasrinivasan/Scripts/quarterly_pipeline_api.py \
  --rep "sean.adamski@astronomer.io" \
  --quarter "Q1 2026"
```

## What Gets Generated

The script will create:

```
~/Pipeline Reports/{Full Name}/Q{N}_{YEAR}/
├── Pipeline_Report.md          # Summary table with all opportunities
└── Accounts/
    ├── {Account1}/
    │   └── gong_transcripts.md  # Full call transcripts for analysis
    ├── {Account2}/
    │   └── gong_transcripts.md
    └── ...
```

## Output Format

After the script completes successfully, present:

```markdown
✓ Q{N} {YEAR} Pipeline Report Generated for {Full Name}

📊 Pipeline Summary:
  • Total Opportunities: {count}
  • Total Pipeline Value: ${amount}
  • Calls Analyzed: {call_count}

📁 Location: ~/Pipeline Reports/{Full Name}/Q{N}_{YEAR}/

🔥 Key Opportunities:
  • {Account}: ${amount} at {stage} ({probability}%)
  • {Account}: ${amount} at {stage} ({probability}%)
  ...

📄 Gong Transcripts Generated:
  • {Account1}: {X} calls
  • {Account2}: {Y} calls
  ...

⚡ Cache: Results cached for 24 hours. Use --refresh to update.
```

## Performance

- **First run:** ~3-5 minutes (fetches calls + transcripts from Gong API)
- **Cached run:** Instant (uses cached data)
- **Cache location:** `~/claude-work/gong-cache/quarterly/{rep_name}_q{n}_{year}.json`
- **Cache expiry:** 24 hours (configurable)

## Important Notes

**Fiscal Quarters:**
- Q1 = Feb 1 - Apr 30
- Q2 = May 1 - Jul 31
- Q3 = Aug 1 - Oct 31
- Q4 = Nov 1 - Jan 31

**What's Included:**
- ✅ Pipeline opportunities table (amount, stage, probability, close date)
- ✅ Full Gong call transcripts per account (with speakers, topics)
- ✅ Call metadata (date, duration, participants)
- ✅ Account-level organization

**API Requirements:**
- Requires GONG_ACCESS_KEY and GONG_SECRET_KEY environment variables
- Fetches fresh data from Gong on first run
- Rep must have participated in calls to be included

## Error Handling

**If script fails:**
1. Verify GONG_ACCESS_KEY and GONG_SECRET_KEY are set
2. Confirm rep email exists in Gong system
3. Check if rep has any calls in the specified quarter
4. Try with `--refresh` flag to bypass cache

**If no opportunities found:**
- Rep may have no calls in that quarter
- Or rep doesn't own opportunities closing in that timeframe
- Suggest checking a different quarter or verifying the rep email

**If accounts show as "Unknown":**
- This is normal if CRM context is incomplete
- The script falls back to parsing account names from opportunity names
- Format: "Account Name - S1" or "Account Name - Renewal Q1-FY-2027"

## Follow-Up Actions

After generating the report, offer to:
1. Analyze specific accounts for gaps (using the transcript data)
2. Compare to previous quarter
3. Generate a close plan for specific deals
4. Refresh with latest data (--refresh flag)
5. Export in different format

## Use Cases

This report is perfect for:
- **Gap analysis** - Read transcripts to find missing MEDDPICC elements
- **Deal reviews** - Full context on what's been discussed
- **Forecast calls** - Opportunity pipeline + supporting evidence
- **Handoffs** - Complete deal context for SEs/CSMs
- **QBRs** - Historical record of customer conversations
