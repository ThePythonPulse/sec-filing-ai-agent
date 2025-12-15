# SEC Filing Research Agent - Design Document

## Overview

An **AI-powered autonomous agent** that monitors SEC EDGAR filings in real-time, uses Claude AI for intelligent analysis, maintains historical context, and generates daily intelligence reports with real-time alerts for high-priority signals.

### What Makes This a True AI Agent

Unlike simple data pipelines that apply deterministic rules, this agent:

1. **Uses LLM Reasoning**: Claude AI analyzes filings and provides intelligent insights beyond rule-based scoring
2. **Contextual Understanding**: AI interprets transaction significance based on insider roles, historical patterns, and market context
3. **Generates Actionable Intelligence**: Produces investment recommendations, not just data summaries
4. **Adaptive Analysis**: Responds to nuanced patterns that rule-based systems would miss

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           SEC FILING RESEARCH AGENT                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐         │
│  │  DATA INGESTION │    │   PROCESSING    │    │     OUTPUT      │         │
│  │     LAYER       │───▶│     LAYER       │───▶│     LAYER       │         │
│  └─────────────────┘    └─────────────────┘    └─────────────────┘         │
│          │                      │                      │                    │
│          ▼                      ▼                      ▼                    │
│  ┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐         │
│  │ • SEC EDGAR API │    │ • Filing Parser │    │ • Daily Report  │         │
│  │ • RSS Feeds     │    │ • Categorizer   │    │ • Real-time     │         │
│  │ • Bulk Downloads│    │ • Scorer        │    │   Alerts        │         │
│  │                 │    │ • Claude AI     │    │ • AI Intel      │         │
│  │                 │    │   Analyzer      │    │   Brief         │         │
│  └─────────────────┘    └─────────────────┘    └─────────────────┘         │
│                                │                                            │
│                                ▼                                            │
│                    ┌─────────────────────────┐                              │
│                    │   HISTORICAL CONTEXT    │                              │
│                    │       DATABASE          │                              │
│                    │  • Insider history      │                              │
│                    │  • Institutional pos.   │                              │
│                    │  • Company events       │                              │
│                    │  • Filing patterns      │                              │
│                    └─────────────────────────┘                              │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Detailed Component Flow Charts

### Overall Agent Workflow

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                        SEC FILING AGENT - MAIN WORKFLOW                         │
└────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────┐
    │   START     │
    │  (Cron/CLI) │
    └──────┬──────┘
           │
           ▼
    ┌─────────────────┐
    │ Load Config &   │
    │ Initialize DB   │
    └────────┬────────┘
           │
           ▼
    ┌─────────────────┐     No      ┌─────────────────┐
    │ Check: Is this  │────────────▶│ Run Real-time   │
    │ scheduled daily │             │ RSS Monitor     │
    │ report?         │             │ (continuous)    │
    └────────┬────────┘             └────────┬────────┘
           │ Yes                             │
           ▼                                 │
    ┌─────────────────┐                      │
    │ Fetch All Form  │                      │
    │ Types (4, 8-K,  │◀─────────────────────┘
    │ 13F, S-1, 13D)  │
    └────────┬────────┘
           │
           ▼
    ┌─────────────────┐
    │ For Each Filing │◀──────────────────────┐
    │ - Parse XML     │                       │
    │ - Categorize    │                       │
    │ - Score         │                       │
    └────────┬────────┘                       │
           │                                  │
           ▼                                  │
    ┌─────────────────┐     Yes               │
    │ Score >= 100?   │─────────┐             │
    │ (HIGH/CRITICAL) │         │             │
    └────────┬────────┘         │             │
           │ No                 ▼             │
           │          ┌─────────────────┐     │
           │          │ Send Real-time  │     │
           │          │ Alert           │     │
           │          └────────┬────────┘     │
           │                   │              │
           ▼                   ▼              │
    ┌─────────────────┐                       │
    │ Store in        │                       │
    │ Database        │                       │
    └────────┬────────┘                       │
           │                                  │
           ▼                                  │
    ┌─────────────────┐     Yes               │
    │ More filings?   │───────────────────────┘
    └────────┬────────┘
           │ No
           ▼
    ┌─────────────────┐
    │ Generate Daily  │
    │ Report (MD)     │
    └────────┬────────┘
           │
           ▼
    ┌─────────────────┐
    │     END         │
    └─────────────────┘
```

### Data Ingestion Flow

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                           DATA INGESTION LAYER                                  │
└────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────┐
    │  RSS Monitor    │
    │  (Real-time)    │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │ Poll SEC RSS    │
    │ feeds/type:     │
    │ - Form 4        │
    │ - 8-K           │
    │ - 13F           │
    │ - S-1           │
    │ - 13D/13G       │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │ Parse RSS XML   │
    │ Extract:        │
    │ - Company name  │
    │ - CIK           │
    │ - Accession #   │
    │ - Filing date   │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐     Yes     ┌─────────────────┐
    │ Already         │────────────▶│ Skip (already   │
    │ processed?      │             │ in database)    │
    └────────┬────────┘             └─────────────────┘
             │ No
             ▼
    ┌─────────────────┐
    │ Rate Limiter    │
    │ (10 req/sec)    │
    │ with backoff    │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │ Fetch Filing    │
    │ Documents:      │
    │ - Index JSON    │
    │ - XML document  │
    │ - Full text     │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │ Return Filing   │
    │ object to       │
    │ Processing      │
    └─────────────────┘
```

### Filing Processing Flow

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                          PROCESSING LAYER                                       │
└────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────┐
    │ Receive Filing  │
    │ from Ingestion  │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │ CATEGORIZER     │
    │ Determine type: │
    └────────┬────────┘
             │
    ┌────────┴────────────────────────────────────────┐
    │                                                  │
    ▼                ▼              ▼                  ▼
┌────────┐    ┌────────┐    ┌────────────┐    ┌────────────┐
│Form 4  │    │  8-K   │    │   13F      │    │  S-1/13D   │
│Parser  │    │Parser  │    │  Parser    │    │  Parser    │
└───┬────┘    └───┬────┘    └─────┬──────┘    └─────┬──────┘
    │             │               │                  │
    ▼             ▼               ▼                  ▼
┌────────┐    ┌────────┐    ┌────────────┐    ┌────────────┐
│Extract:│    │Extract:│    │Extract:    │    │Extract:    │
│-Insider│    │-Item   │    │-Institution│    │-Filer info │
│-Shares │    │ codes  │    │-Holdings   │    │-Stake %    │
│-Price  │    │-Events │    │-Changes    │    │-Intent     │
│-Type   │    │        │    │            │    │            │
└───┬────┘    └───┬────┘    └─────┬──────┘    └─────┬──────┘
    │             │               │                  │
    └─────────────┴───────────────┴──────────────────┘
                           │
                           ▼
               ┌─────────────────────┐
               │  PRIORITY SCORER    │
               │                     │
               │  Input factors:     │
               │  - Transaction type │
               │  - Insider role     │
               │  - Dollar value     │
               │  - Historical ctx   │
               │  - Pattern signals  │
               └──────────┬──────────┘
                          │
                          ▼
               ┌─────────────────────┐
               │  Calculate Score    │
               │  (0-200+ points)    │
               │                     │
               │  Assign Priority:   │
               │  >=150: CRITICAL    │
               │  100-149: HIGH      │
               │  50-99: MEDIUM      │
               │  0-49: LOW          │
               │  <0: MONITOR        │
               └──────────┬──────────┘
                          │
                          ▼
               ┌─────────────────────┐
               │  Return Scored      │
               │  Filing Result      │
               └─────────────────────┘
```

### Historical Context Flow

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                        HISTORICAL CONTEXT DATABASE                              │
└────────────────────────────────────────────────────────────────────────────────┘

                    ┌─────────────────┐
                    │ Filing Arrives  │
                    │ for Context     │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
        ▼                    ▼                    ▼
┌───────────────┐   ┌───────────────┐   ┌───────────────┐
│ FORM 4        │   │ 13F           │   │ 13D/8-K       │
│ Context       │   │ Context       │   │ Context       │
└───────┬───────┘   └───────┬───────┘   └───────┬───────┘
        │                   │                   │
        ▼                   ▼                   ▼
┌───────────────┐   ┌───────────────┐   ┌───────────────┐
│Query:         │   │Query:         │   │Query:         │
│-Last purchase │   │-Previous qtr  │   │-Prior filings │
│-Buy history   │   │-Position Δ    │   │-Event history │
│-Cluster buys  │   │-Is tracked?   │   │-Activist hist │
│-Total txns    │   │-Qtr held      │   │-Company 8Ks   │
└───────┬───────┘   └───────┬───────┘   └───────┬───────┘
        │                   │                   │
        └───────────────────┼───────────────────┘
                            │
                            ▼
               ┌────────────────────────┐
               │  Context Dict:         │
               │  {                     │
               │   cluster_buy_count,   │
               │   last_purchase_days,  │
               │   is_tracked_fund,     │
               │   previous_position,   │
               │   is_known_activist    │
               │  }                     │
               └────────────┬───────────┘
                            │
                            ▼
               ┌────────────────────────┐
               │  Return to Scorer      │
               │  for bonus/penalty     │
               │  calculations          │
               └────────────────────────┘
```

### Output Generation Flow

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                            OUTPUT LAYER                                         │
└────────────────────────────────────────────────────────────────────────────────┘

               ┌─────────────────────┐
               │ Scored Filings      │
               │ Ready for Output    │
               └──────────┬──────────┘
                          │
         ┌────────────────┴────────────────┐
         │                                 │
         ▼                                 ▼
┌─────────────────┐               ┌─────────────────┐
│ Priority >=100? │──── Yes ─────▶│ ALERT           │
│ (HIGH/CRITICAL) │               │ DISPATCHER      │
└────────┬────────┘               └────────┬────────┘
         │ No                              │
         │                                 ▼
         │                     ┌─────────────────────┐
         │                     │ Format Alert:       │
         │                     │ - Priority emoji    │
         │                     │ - Company name      │
         │                     │ - Key signal        │
         │                     │ - SEC filing link   │
         │                     └────────┬────────────┘
         │                              │
         │                              ▼
         │                     ┌─────────────────────┐
         │                     │ Write to:           │
         │                     │ reports/alerts/     │
         │                     │ {date}_{acc}.md     │
         │                     └─────────────────────┘
         │
         ▼
┌─────────────────────┐
│ REPORT GENERATOR    │
│ (Daily Summary)     │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────────────────────────────┐
│ Aggregate Day's Filings:                    │
│                                             │
│ 1. Executive Summary                        │
│    - Total filings count                    │
│    - Priority breakdown                     │
│                                             │
│ 2. Insider Trading Section                  │
│    - Top purchases (sorted by score)        │
│    - Notable sales                          │
│    - Stock awards/grants                    │
│                                             │
│ 3. Material Events Section                  │
│    - Sorted by priority                     │
│    - Item codes + descriptions              │
│                                             │
│ 4. Other Categories                         │
│    - IPO registrations                      │
│    - Institutional changes                  │
│    - Activist positions                     │
└──────────────────────┬──────────────────────┘
                       │
                       ▼
           ┌─────────────────────┐
           │ Write Markdown:     │
           │ reports/            │
           │ daily_{date}.md     │
           └─────────────────────┘
```

---

## AI Agent Integration

### Claude AI Analyzer

The agent uses Claude (Anthropic) for intelligent analysis of SEC filings. This transforms the system from a deterministic data pipeline into a true AI agent.

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                            AI ANALYZER MODULE                                   │
└────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────────┐
    │ Processed Filing    │
    │ + Score + Context   │
    └──────────┬──────────┘
               │
               ▼
    ┌─────────────────────────────────────────────────────────────┐
    │                    CLAUDE AI ANALYZER                        │
    │                                                              │
    │  ┌─────────────────┐  ┌─────────────────┐  ┌──────────────┐ │
    │  │ Transaction     │  │ Material Event  │  │ Daily Intel  │ │
    │  │ Analysis        │  │ Analysis        │  │ Brief        │ │
    │  │                 │  │                 │  │              │ │
    │  │ - Signal rating │  │ - Classification│  │ - Key signals│ │
    │  │ - Key points    │  │   (catalyst/    │  │ - Watchlist  │ │
    │  │ - Recommends    │  │    red flag)    │  │ - Red flags  │ │
    │  │ - Confidence    │  │ - Impact assess │  │ - Context    │ │
    │  └─────────────────┘  └─────────────────┘  └──────────────┘ │
    │                                                              │
    └──────────────────────────┬───────────────────────────────────┘
                               │
                               ▼
    ┌─────────────────────────────────────────────────────────────┐
    │                     AI INSIGHT OUTPUT                        │
    │                                                              │
    │  {                                                           │
    │    "signal_strength": "CRITICAL | HIGH | MEDIUM | LOW",     │
    │    "summary": "AI-generated analysis",                       │
    │    "key_points": ["point1", "point2"],                       │
    │    "recommendation": "Actionable advice",                    │
    │    "confidence": 0.85                                        │
    │  }                                                           │
    └─────────────────────────────────────────────────────────────┘
```

### AI Analysis Capabilities

| Function | Description | Input | Output |
|----------|-------------|-------|--------|
| `analyze_insider_transaction()` | Evaluate insider buy/sell significance | Transaction details + context | AIInsight with signal rating |
| `analyze_material_event()` | Assess 8-K filing impact | Event items + text | AIInsight with classification |
| `generate_daily_intelligence_brief()` | Create executive summary | Day's filings | Formatted markdown brief |

### System Prompts

The AI analyzer uses specialized prompts for SEC analysis:

1. **Agent Prompt**: Expert SEC analyst persona with deep knowledge of Form 4, 8-K, 13F, 13D/G, S-1
2. **Transaction Significance**: Evaluates insider trades for investment signals
3. **Material Event Analysis**: Classifies 8-K events as CATALYST, NEUTRAL, or RED FLAG
4. **Daily Summary**: Generates executive intelligence brief with key signals and watchlist

---

## Data Sources

### Primary: SEC EDGAR API (Free, No Auth Required)

| Endpoint | URL Pattern | Use Case |
|----------|-------------|----------|
| **Submissions** | `https://data.sec.gov/submissions/CIK{cik}.json` | Company filing history, metadata |
| **Company Facts** | `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json` | Financial data extraction |
| **Company Concept** | `https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json` | Specific financial metrics |
| **Frames** | `https://data.sec.gov/api/xbrl/frames/{taxonomy}/{tag}/{unit}/{period}.json` | Cross-company comparisons |
| **Full-Text Search** | `https://efts.sec.gov/LATEST/search-index?q={query}` | Search filing contents |

### Real-Time Feeds

| Feed | URL | Update Frequency |
|------|-----|------------------|
| **Latest Filings RSS** | `https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form}&output=atom` | Real-time |
| **Structured Data RSS** | `https://www.sec.gov/structureddata/rss-feeds` | Every 10 minutes |
| **Daily Index** | `https://www.sec.gov/Archives/edgar/daily-index/` | Daily |

### Bulk Downloads (Nightly)

| File | URL | Contents |
|------|-----|----------|
| **submissions.zip** | `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip` | All filer submission history |
| **companyfacts.zip** | `https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip` | All XBRL financial data |

### Rate Limits
- **10 requests/second** maximum
- Must include User-Agent header with contact info
- Submissions API: < 1 second delay
- XBRL APIs: < 1 minute delay

---

## Filing Categories & Priority Scoring

### Category 1: New IPO Registrations
**Forms:** S-1, S-1/A, F-1, F-1/A

| Signal | Score | Rationale |
|--------|-------|-----------|
| Initial S-1 filing | +100 | First public signal of IPO intent |
| S-1/A amendment | +30 | Progress toward IPO |
| Tech/AI sector | +50 | Aligned with investment thesis |
| Revenue > $100M | +40 | Established business |
| VC-backed (known firms) | +30 | Quality signal |

**Historical Context:**
- Time since initial S-1 (typical IPO timeline: 3-6 months)
- Number of amendments (more = complex/delayed)
- Comparable recent IPOs in sector

---

### Category 2: Insider Trading Activity
**Forms:** Form 4, Form 3, Form 5

| Signal | Score | Rationale |
|--------|-------|-----------|
| CEO/CFO purchase | +80 | Highest conviction signal |
| Director purchase | +50 | Board-level confidence |
| Cluster buying (3+ insiders in 7 days) | +100 | Strong collective signal |
| Purchase > $500K | +60 | Meaningful personal stake |
| Purchase > $1M | +90 | Very high conviction |
| First purchase in 12+ months | +40 | Breaking pattern |
| Officer sale > 50% holdings | -70 | Potential concern |
| 10b5-1 plan sale | -10 | Planned, less signal value |

**Historical Context:**
- Insider's trading history (frequency, timing, outcomes)
- Historical price performance after insider buys
- Insider's total holdings and % change

---

### Category 3: Institutional Holdings (13F)
**Forms:** 13F, 13F-HR, 13F-NT

| Signal | Score | Rationale |
|--------|-------|-----------|
| Top-tier fund new position | +70 | Smart money entering |
| Position increase > 50% | +50 | Growing conviction |
| Multiple funds adding same stock | +80 | Institutional consensus |
| Activist fund new position | +60 | Potential catalyst |
| Major fund exit | -50 | Smart money leaving |

**Tracked Institutions (Examples):**
- Berkshire Hathaway
- Renaissance Technologies
- Bridgewater Associates
- ARK Invest
- Tiger Global
- Sequoia Capital (public holdings)

**Historical Context:**
- Fund's historical hit rate
- Position sizing relative to AUM
- Holding period patterns

---

### Category 4: Material Events (8-K)
**Forms:** 8-K, 8-K/A

| Item Code | Event Type | Base Score |
|-----------|------------|------------|
| 1.01 | Material Agreement | +40 |
| 1.02 | Termination of Agreement | -30 |
| 2.01 | Acquisition/Disposition | +60 |
| 2.02 | Results of Operations | +30 |
| 2.05 | Costs/Restructuring | -40 |
| 2.06 | Material Impairment | -60 |
| 4.01 | Auditor Change | -50 (flag) |
| 4.02 | Non-Reliance on Financials | -100 (alert) |
| 5.02 | Officer Departure/Appointment | ±30 |
| 7.01 | Regulation FD Disclosure | +20 |
| 8.01 | Other Events | +10 |

**AI Analysis Required:**
- Extract key terms from 8-K text
- Identify partnership/customer names
- Detect sentiment and magnitude

---

### Category 5: Activist Investors & Large Stakes
**Forms:** 13D, 13D/A, 13G, 13G/A

| Signal | Score | Rationale |
|--------|-------|-----------|
| New 13D filing (activist intent) | +90 | Activist taking position |
| 13D stake increase | +50 | Growing activist position |
| Known activist investor | +70 | Track record of catalysts |
| 13G to 13D conversion | +80 | Passive turning active |
| 13D stake decrease | -30 | Activist reducing exposure |
| New 13G (passive > 5%) | +40 | Large passive stake |

**Tracked Activists:**
- Carl Icahn
- Elliott Management
- Third Point (Dan Loeb)
- Starboard Value
- ValueAct Capital
- Pershing Square (Bill Ackman)

---

### Category 6: Offerings & Dilution Risk
**Forms:** S-3, S-3/A, 424B, EFFECT

| Signal | Score | Rationale |
|--------|-------|-----------|
| Shelf registration (S-3) | -20 | Potential future dilution |
| At-the-market offering | -40 | Ongoing dilution |
| Secondary offering priced | -50 | Immediate dilution |
| Insider selling via S-3 | -60 | Insiders exiting |
| Convertible note offering | -30 | Future dilution risk |

---

## Priority Alert Thresholds

| Priority | Score Range | Action |
|----------|-------------|--------|
| 🔴 **CRITICAL** | ≥ 150 | Immediate real-time alert |
| 🟠 **HIGH** | 100-149 | Real-time alert |
| 🟡 **MEDIUM** | 50-99 | Include in daily report highlights |
| 🟢 **LOW** | 0-49 | Include in daily report |
| ⚪ **MONITOR** | < 0 | Track but may indicate risk |

---

## Historical Context Database Schema

### Tables

```sql
-- Company master data
companies (
    cik TEXT PRIMARY KEY,
    ticker TEXT,
    name TEXT,
    sic_code TEXT,
    sector TEXT,
    market_cap_category TEXT,  -- small/mid/large
    first_filing_date DATE,
    last_updated TIMESTAMP
)

-- Insider information
insiders (
    id INTEGER PRIMARY KEY,
    cik TEXT,
    name TEXT,
    title TEXT,
    is_officer BOOLEAN,
    is_director BOOLEAN,
    is_ten_percent_owner BOOLEAN
)

-- Insider transactions
insider_transactions (
    id INTEGER PRIMARY KEY,
    insider_id INTEGER,
    company_cik TEXT,
    filing_date DATE,
    transaction_date DATE,
    transaction_type TEXT,  -- P=Purchase, S=Sale, A=Award
    shares INTEGER,
    price_per_share DECIMAL,
    total_value DECIMAL,
    shares_owned_after INTEGER,
    form_type TEXT
)

-- Institutional holdings (from 13F)
institutional_holdings (
    id INTEGER PRIMARY KEY,
    institution_cik TEXT,
    institution_name TEXT,
    company_cik TEXT,
    report_date DATE,
    shares INTEGER,
    value DECIMAL,
    change_shares INTEGER,
    change_pct DECIMAL,
    is_new_position BOOLEAN,
    is_exit BOOLEAN
)

-- IPO tracking
ipo_tracker (
    id INTEGER PRIMARY KEY,
    company_cik TEXT,
    initial_s1_date DATE,
    latest_amendment_date DATE,
    amendment_count INTEGER,
    proposed_amount DECIMAL,
    status TEXT,  -- filed/amended/effective/withdrawn
    sector TEXT,
    lead_underwriters TEXT
)

-- 8-K events
material_events (
    id INTEGER PRIMARY KEY,
    company_cik TEXT,
    filing_date DATE,
    event_items TEXT,  -- JSON array of item codes
    summary TEXT,
    sentiment_score DECIMAL,
    priority_score INTEGER
)

-- Large stakeholders (13D/13G)
large_stakeholders (
    id INTEGER PRIMARY KEY,
    filer_cik TEXT,
    filer_name TEXT,
    company_cik TEXT,
    filing_date DATE,
    form_type TEXT,  -- 13D or 13G
    percent_owned DECIMAL,
    shares_owned INTEGER,
    is_activist BOOLEAN,
    intent_summary TEXT
)

-- Filing processing log
filing_log (
    accession_number TEXT PRIMARY KEY,
    company_cik TEXT,
    form_type TEXT,
    filing_date DATE,
    processed_at TIMESTAMP,
    priority_score INTEGER,
    category TEXT,
    alert_sent BOOLEAN
)
```

---

## Daily Report Template

```markdown
═══════════════════════════════════════════════════════════════════════════════
                    SEC FILING DAILY INTELLIGENCE REPORT
                    Generated: {date} at {time}
                    Report Period: {start_date} to {end_date}
═══════════════════════════════════════════════════════════════════════════════

## 📊 EXECUTIVE SUMMARY

| Metric | Count |
|--------|-------|
| Total Filings Processed | {count} |
| Critical Priority Signals | {critical_count} |
| High Priority Signals | {high_count} |
| New IPO Registrations | {ipo_count} |
| Significant Insider Activity | {insider_count} |
| Notable 13F Changes | {13f_count} |
| Material Events | {8k_count} |
| Activist Activity | {activist_count} |

---

## 🚀 NEW IPO REGISTRATIONS

### {company_name} ({sector})
- **Form:** {form_type} | **Filed:** {date}
- **Seeking:** ${amount}
- **Status:** {initial/amendment #X}
- **Lead Underwriters:** {underwriters}
- **Summary:** {ai_generated_summary}
- **Historical Context:** {time_in_process}, {comparable_ipos}

---

## 💼 INSIDER TRADING SIGNALS

### 🟢 BULLISH: {company_name} ({ticker}) - Score: {score}
**Cluster Buy Detected**

| Insider | Title | Transaction | Shares | Value | Holdings After |
|---------|-------|-------------|--------|-------|----------------|
| {name} | {title} | Purchase | {shares} | ${value} | {total} |

**Historical Context:**
- Last insider purchase: {date} ({days_ago} days ago)
- {insider_name} historical buys: {win_rate}% profitable at 6 months
- Total insider buying (7 days): ${total_value}

---

### 🔴 NOTABLE SELLS: {company_name} ({ticker})

| Insider | Title | Transaction | Shares | Value | % of Holdings |
|---------|-------|-------------|--------|-------|---------------|
| {name} | {title} | Sale | {shares} | ${value} | {pct}% |

**Context:** {10b5-1 plan / discretionary / first sale in X months}

---

## 🏛️ INSTITUTIONAL HOLDINGS (13F)

### New Positions by Notable Funds

| Fund | Company | Shares | Value | % of Portfolio |
|------|---------|--------|-------|----------------|
| {fund_name} | {company} ({ticker}) | {shares} | ${value} | {pct}% |

### Significant Position Changes

| Fund | Company | Change | New Position | Signal |
|------|---------|--------|--------------|--------|
| {fund_name} | {company} | +{pct}% | ${value} | 📈 Adding |
| {fund_name} | {company} | -{pct}% | ${value} | 📉 Reducing |

### Fund Exits

| Fund | Company | Previous Position | Context |
|------|---------|-------------------|---------|
| {fund_name} | {company} | ${value} | {held_for_X_quarters} |

---

## ⚡ MATERIAL EVENTS (8-K)

### High Priority Events

#### {company_name} ({ticker}) - {event_type}
- **Filed:** {date}
- **Item(s):** {item_codes}
- **Summary:** {ai_generated_summary}
- **Impact Assessment:** {HIGH/MEDIUM/LOW}
- **Key Details:** {extracted_details}

---

## 🦈 ACTIVIST & LARGE STAKE ACTIVITY

### New 13D Filings (Activist Intent)

| Investor | Target | Stake | Intent |
|----------|--------|-------|--------|
| {investor_name} | {company} ({ticker}) | {pct}% | {summary} |

**Historical Context:** {investor_name} past campaigns: {success_rate}

### 13G Filings (Passive Stakes > 5%)

| Investor | Target | Stake |
|----------|--------|-------|
| {investor_name} | {company} ({ticker}) | {pct}% |

---

## ⚠️ RISK SIGNALS

### Offerings & Dilution

| Company | Form | Type | Amount | Impact |
|---------|------|------|--------|--------|
| {company} | S-3 | Shelf Registration | ${amount} | Potential dilution |

### Red Flags

| Company | Signal | Details |
|---------|--------|---------|
| {company} | Auditor Change | {old} → {new} |
| {company} | Late Filing | NT 10-K filed |

---

## 📈 WEEKLY TRENDS

### Most Active Sectors (by filing count)
1. {sector_1}: {count} filings
2. {sector_2}: {count} filings
3. {sector_3}: {count} filings

### Insider Buying vs Selling (7-day rolling)
- Total Insider Purchases: ${amount} ({count} transactions)
- Total Insider Sales: ${amount} ({count} transactions)
- Buy/Sell Ratio: {ratio}

---

*Report generated by SEC Filing Research Agent*
*Data source: SEC EDGAR (https://www.sec.gov/edgar)*
═══════════════════════════════════════════════════════════════════════════════
```

---

## Real-Time Alert Format

```markdown
🚨 SEC FILING ALERT - {PRIORITY}

**{CATEGORY}:** {headline}
**Company:** {name} ({ticker})
**Filed:** {datetime}
**Score:** {score}

{brief_summary}

**Key Details:**
{bullet_points}

**Historical Context:**
{context}

**Filing Link:** {sec_url}
```

---

## Implementation Components

### 1. Data Ingestion Module
```
src/
├── ingestion/
│   ├── edgar_client.py      # SEC API wrapper with rate limiting
│   ├── rss_monitor.py       # Real-time RSS feed polling
│   ├── bulk_downloader.py   # Nightly bulk data sync
│   └── filing_fetcher.py    # Individual filing retrieval
```

### 2. Processing Module
```
src/
├── processing/
│   ├── parsers/
│   │   ├── form4_parser.py      # Insider trading forms
│   │   ├── form13f_parser.py    # Institutional holdings
│   │   ├── form13d_parser.py    # Activist filings
│   │   ├── form8k_parser.py     # Material events
│   │   ├── forms1_parser.py     # IPO registrations
│   │   └── forms3_parser.py     # Shelf registrations
│   ├── categorizer.py           # Filing classification
│   └── scorer.py                # Priority scoring engine
```

### 3. AI Analysis Module
```
src/
├── ai/
│   ├── __init__.py              # Module exports
│   ├── analyzer.py              # Claude AI analyzer (AIAnalyzer class)
│   └── prompts.py               # System prompts for SEC analysis
```

### 4. Historical Context Module
```
src/
├── context/
│   ├── database.py          # SQLite/PostgreSQL interface
│   ├── insider_tracker.py   # Insider history analysis
│   ├── institution_tracker.py # Fund position tracking
│   ├── company_tracker.py   # Company event history
│   └── pattern_detector.py  # Cross-filing pattern detection
```

### 5. Output Module
```
src/
├── output/
│   ├── report_generator.py  # Daily markdown report
│   ├── alert_dispatcher.py  # Real-time alerts
│   └── templates/
│       ├── daily_report.md
│       └── alert.md
```

### 6. Scripts
```
scripts/
├── generate_report.py       # Standard daily report generator
├── generate_ai_report.py    # AI-powered intelligence report
└── quick_test.py            # Quick functionality test
```

### 7. Orchestration
```
src/
├── agent.py                 # Main agent orchestration
├── scheduler.py             # Task scheduling (daily, real-time)
├── config.py                # Configuration management
└── cli.py                   # Command-line interface
```

---

## Configuration Options

```yaml
# config.yaml

# API Settings
sec_edgar:
  rate_limit: 10  # requests per second
  user_agent: "MyCompany research@mycompany.com"

# Monitoring Settings
monitoring:
  rss_poll_interval: 60  # seconds
  forms_to_track:
    - "4"
    - "S-1"
    - "S-1/A"
    - "8-K"
    - "13F-HR"
    - "13D"
    - "13G"
    - "S-3"
    - "424B"

# Scoring Thresholds
alerts:
  critical_threshold: 150
  high_threshold: 100
  medium_threshold: 50

# Market Cap Filters (optional)
filters:
  include_small_cap: true   # < $2B
  include_mid_cap: true     # $2B - $10B
  include_large_cap: true   # > $10B
  sectors: []               # Empty = all sectors

# Historical Context
history:
  insider_lookback_days: 365
  institution_quarters: 8
  event_lookback_days: 180

# Output Settings
output:
  daily_report_time: "06:00"  # UTC
  report_directory: "./reports"
  alert_channels:
    - markdown_file
    # - email
    # - slack
    # - discord
```

---

## Tech Stack Recommendation

| Component | Technology | Rationale |
|-----------|------------|-----------|
| Language | Python 3.11+ | Rich ecosystem, async support |
| HTTP Client | `httpx` + `aiohttp` | Async, rate limiting |
| RSS Parsing | `feedparser` | Standard RSS library |
| XML/HTML Parsing | `lxml`, `beautifulsoup4` | Filing document parsing |
| Database | SQLite (dev) / PostgreSQL (prod) | Simple to complex scaling |
| ORM | SQLAlchemy 2.0 | Async support, migrations |
| Scheduling | `APScheduler` | Built-in cron-like scheduling |
| AI Analysis | Claude API (Anthropic) | Intelligent filing analysis, insights |
| CLI | `typer` | Modern Python CLI framework |
| Testing | `pytest` + `pytest-asyncio` | Async test support |

---

## Development Phases

### Phase 1: Core Infrastructure ✅
- [x] Project setup and configuration
- [x] SEC EDGAR API client with rate limiting
- [x] Database schema and migrations
- [x] Basic filing fetcher

### Phase 2: Filing Parsers ✅
- [x] Form 4 parser (insider trading)
- [x] Form 13F parser (institutional holdings)
- [x] Form 8-K parser (material events)
- [x] Form S-1 parser (IPO registrations)
- [x] Form 13D/13G parser (large stakeholders)

### Phase 3: Analysis Engine ✅
- [x] Priority scoring system
- [x] Historical context tracking
- [x] Pattern detection
- [x] **Claude AI integration** (analyzer.py, prompts.py)

### Phase 4: Output & Alerts ✅
- [x] Daily report generator (generate_report.py)
- [x] **AI-powered intelligence report** (generate_ai_report.py)
- [x] Report templates

### Phase 5: Orchestration (Partial)
- [x] CLI interface
- [ ] Main agent loop (continuous monitoring)
- [ ] Scheduler integration
- [ ] Monitoring and logging

---

## Next Steps

1. ~~**Confirm design**~~ ✅ Design confirmed
2. ~~**Set up project**~~ ✅ Python project with uv package manager
3. ~~**Build SEC client**~~ ✅ EDGAR API wrapper with rate limiting
4. ~~**Implement Form 4 parser**~~ ✅ All major parsers implemented
5. ~~**Add historical tracking**~~ ✅ Context database implemented
6. ~~**Generate first report**~~ ✅ Both standard and AI-powered reports working
7. **Add continuous monitoring** - Implement real-time RSS polling loop
8. **Add email/Slack alerts** - Push notifications for critical signals
9. **Build web dashboard** - Interactive visualization of signals

---

## Running the Agent

### Generate Standard Report
```bash
python scripts/generate_report.py
```
Output: `reports/daily_report_YYYY-MM-DD.md`

### Generate AI-Powered Report
```bash
python scripts/generate_ai_report.py
```
Output: `reports/ai_report_YYYY-MM-DD.md`

Requires `ANTHROPIC_API_KEY` in `.env` file.

---

*Document Version: 2.0*
*Author: Adam Sorenson*
*Created: December 2025*
*Last Updated: December 14, 2025*
