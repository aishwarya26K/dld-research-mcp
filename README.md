# DLD Property Market Research MCP

FastMCP server for completed Dubai Land Department registered sales. The current
import covers June 17 to December 17, 2026. These are not active listings.

## Setup

Use Python 3.11 or newer. Install the project with `python -m pip install -e .`.
Set `DLD_DATABASE_URL` to the Supabase **session pooler** connection string in
the environment of the MCP process. Do not commit the connection string or
paste it into chat. The server uses a read-only transaction for each search.
Grant the database login only `USAGE` on `dld` and `SELECT` on the two tables
for production operation.

The Supabase MCP used during development is separate from this MCP server.

Run `python -m dld_mcp.server` from an environment with the package installed.
The server communicates over STDIO; Codex or another host starts it as needed.
The local Codex registration is named `dld_research` and launches
`scripts/launch_mcp.ps1` over STDIO. The launcher reads a Windows DPAPI-encrypted
credential from `%LOCALAPPDATA%\DldResearchMcp\reader.credential` and sets
`DLD_DATABASE_URL` only for the server process. The login is `dld_mcp_reader`,
which has SELECT access to the two private DLD tables and no INSERT access.
A separate-process STDIO client successfully called `search_transactions` and
returned three real Business Bay sales. Restart Codex or start a new chat after
changing an MCP registration; an existing chat may keep an older server process.

`search_transactions` accepts exact area, project, subtype and room filters,
numeric AED price and square metre ranges, dates, a limit up to 100, and a
cursor for the next page. It returns a source URL and explicitly labels every
result as a completed registration.

`get_recent_sales` returns the latest registrations for a required area or
project, with optional subtype and room filters. It uses the same cursor
pagination and reports the dataset's `data_through` date.
If neither location is supplied, it requests a Dubai area through MCP
elicitation when the client advertises that capability. FastMCP 4 uses
`ctx.elicit()` on handshake connections and an input-required round trip on
the modern stateless protocol. A client without elicitation support receives
`status: input_required` and `missing_fields: ["area_or_project"]`; no database
query runs. Declined or cancelled requests also stop before querying.
Test the interactive STDIO path with
`py -3.11 scripts/test_elicitation_client.py --area "BUSINESS BAY"`.
Omit `--area` to enter an area at the terminal when the MCP client asks.
For the hosted path, set `DLD_TEST_OAUTH_CLIENT_ID` to an already-approved
Python OAuth client ID and run the same script with `--remote`. Its localhost
callback uses port 63609; that redirect must belong to the approved client.
Complete browser authorization when prompted. A Codex connection that does
not advertise elicitation receives the structured `input_required` fallback.

## Tools

| Tool | Result |
| --- | --- |
| `search_transactions` | Filter and page through registered sales |
| `get_recent_sales` | Latest sales in an area or project |
| `find_budget_options` | Explains why purchase options cannot be verified from sales data; returns no price groups |
| `find_comparable_sales` | Matched transactions by area, subtype, rooms and size |
| `compare_areas` | Counts and medians for 2–5 areas |
| `compare_projects` | Counts and medians for 2–5 projects |
| `analyze_price_trends` | Monthly sale counts and medians |
| `estimate_property_value` | Indicative range from at least five matched sales, with required Ready or Off-Plan status |
| `calculate_purchase_costs` | Cash, fees and total costs from caller-supplied rates |
| `calculate_mortgage` | Illustrative fixed-rate amortization from caller-supplied terms |
| `analyze_rental_yield` | Gross yield from caller-supplied rent and purchase price; otherwise reports rental data unavailable |
| `generate_market_report` | Structured area summary and monthly trends |

Analytics use the latest imported batch and label results as completed DLD
sales. The current window is June 17–December 17, 2026, so June and December
are partial months. Market medians may change with the mix of properties sold.
The valuation is a research estimate, not an appraisal or current asking price.
Very low recorded sale values occur in the source CSV. The available fields do
not establish whether each value represents a whole-property purchase. Budget
search therefore returns no groups or purchase options. A current listings
source and whole-property validation are needed for that capability.
The dataset has no rental records; rental yield is calculated only from caller
inputs. Financial calculations do not supply assumed fee or interest rates.
The repeatable [sales data quality audit](docs/data-quality-audit-2026-12-30.md)
documents low-value registrations, repeated transaction numbers, missing
fields, and their limits for market analysis. Run it with
`py -3.11 scripts/audit_sales_quality.py` when reviewing this batch. Audit
thresholds flag records for investigation; they do not delete sales.

## Resources and prompts

The server exposes three fixed JSON resources: `market://data-source` (source
URL, source hash, import timestamp and date coverage), `market://methodology`
(definitions and limitations), and `market://summary` (latest-batch sale count
and median registered price). Dynamic templates are
`transaction://{transaction_id}` (DLD transaction number),
`area://{area_slug}` and `project://{project_slug}` (count, median and dates).
Slugs are lowercase words joined by hyphens, such as `area://business-bay`.
Unknown or ambiguous identifiers fail rather than returning an arbitrary row.
Resources read only the latest import and use the same read-only database login
as tools. The hosted `/mcp` endpoint requires the same OAuth token for resource
and prompt requests as for tool calls.

Five reusable prompts are available: `analyze-my-budget`,
`compare-investment-areas`, `estimate-property-price`,
`prepare-investment-report`, and `explain-market-trends`. Prompts provide host
instructions; they do not query the database themselves. They explicitly
distinguish registered sales from active listings and avoid invented rent or
fee assumptions.
For clients that expose tools but not MCP prompt retrieval, FastMCP also exposes
`list_prompts` and `get_prompt` as tool adapters. These call the same registered
prompts on the server, including its authentication checks; they are not
separate copies of the prompt text.

Run tests with `python -m unittest discover -s tests` after installing the
project. The database integration requires a configured connection string.

## Render deployment preparation

`auth-ui/` is the Supabase OAuth sign-in and consent frontend. It uses the
Supabase JavaScript SDK, preserves `authorization_id` through login, shows the
requesting client and identity scopes, and sends approve or deny decisions to
Supabase Auth. Render deploys it as the free `dld-research-auth` static site.
Build it locally with `cd auth-ui && npm ci && npm run build` using
`VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` at build time. The
publishable key is public client configuration; never use a Supabase secret key
in this site. Render must have the same two build-time variables. The static
site rewrites `/login` and `/oauth/consent` to the SPA entrypoint.

Deploy the static site first. Once its HTTPS URL works, set Supabase Auth's
Site URL to that origin and keep the OAuth Authorization Path as
`/oauth/consent`. Add `https://<auth-site>/oauth/consent` to Supabase Auth's
allowed redirect URLs for account confirmation. Test sign-up/sign-in and the
consent page before enabling Dynamic OAuth Apps or connecting an MCP client.
The default `http://localhost:3000` Site URL is only a placeholder and cannot
complete a hosted OAuth flow.

The hosted entrypoint is `python -m dld_mcp.http`. It serves Streamable HTTP at
`/mcp` and a process-liveness endpoint at `/health`. It refuses to start unless
the read-only database URL, public HTTPS origin, and OAuth provider configuration
are present. The existing `dld_mcp.server` entrypoint remains local STDIO.

`render.yaml` defines a free static Auth site and a free MCP web service
in Frankfurt. Render installs
the package with `pip install .` and starts the hosted entrypoint. Its
`RENDER_EXTERNAL_URL` supplies the public origin automatically; set
`DLD_MCP_BASE_URL` only when using a different public HTTPS origin. The
following variables must be entered in Render's environment settings:

| Variable | Purpose |
| --- | --- |
| `DLD_DATABASE_URL` | Read-only Supabase PostgreSQL session-pooler URL; a secret |
| `DLD_SUPABASE_URL` | Supabase project HTTPS origin (set in `render.yaml`) |
| `DLD_MCP_ALLOWED_CLIENT_IDS` | Comma-separated approved Supabase OAuth client IDs |
| `DLD_SUPABASE_JWT_ALGORITHM` | Supabase Auth signing algorithm, `ES256` (default) or `RS256`; must match the project's JWKS |

Render Free web services spin down when idle, so the first MCP connection
after inactivity can time out while the instance starts. This tier is for
deployment and authentication testing, not an availability guarantee.

The HTTP server uses Supabase Auth for OAuth discovery, then requires a signed
access token with this exact `/mcp` URL as its audience and an approved OAuth
`client_id`. It rejects ordinary Supabase session tokens. Configure an asymmetric
Supabase Auth signing key (`ES256` or `RS256`), enable Supabase OAuth 2.1, and
provide its required authorization UI and consent flow. The custom access token
hook in `supabase/migrations/20261229163009_add_mcp_oauth_audience_hook.sql`
sets the MCP audience only for clients listed in the private
`dld_auth.approved_mcp_clients` table. After applying the migration, select
`dld_auth.mcp_access_token_hook` in Supabase Auth Hooks → Custom Access Token.
Once the Render `/mcp` URL and OAuth client ID exist, approve the client with:

```sql
insert into dld_auth.approved_mcp_clients (client_id, resource_url)
values ('<approved-client-id>', 'https://<your-render-host>/mcp');
```

Use the same client ID in `DLD_MCP_ALLOWED_CLIENT_IDS` on Render. Dynamic
registration may initially yield a client ID not yet approved; approve it and
then reconnect to get a fresh token. Do not assign the MCP audience to every
OAuth client. The existing Supabase tables remain private; an authenticated
MCP user receives only the DLD sales research tools. Any future saved user
reports need separate per-user authorization before they are exposed.

The repository must exclude the DLD CSVs, local DPAPI credential, database
password, and `.env` files. Create the Git repository and review its staged
files before publishing it. A hosted MCP deployment still needs a successful
authenticated end-to-end call and a data-quality review of unusually low DLD
transaction values before it is presented as production-grade market analysis.
