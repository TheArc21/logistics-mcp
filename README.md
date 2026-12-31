# logistics-mcp

A natural language supply chain analytics tool built on MCP (Model Context Protocol) and Claude API. Ask plain English questions about carrier performance, warehouse costs, shipping delays, and customer order volumes — and get analyst-quality answers backed by live SQL queries.

> "Which carrier should I avoid for on-time delivery?" → Claude queries the database → returns ranked analysis with a recommendation.

Built as a portfolio project demonstrating NLP-to-SQL architecture, MCP tool integration, and supply chain domain knowledge.

---

## What This Project Demonstrates

- **NLP-to-SQL** — natural language questions translated to live database queries via Claude API agentic loop
- **MCP architecture** — custom AI tool server exposing structured data to LLMs using Anthropic's Model Context Protocol
- **SQL analytics** — multi-table JOIN queries, aggregations, and grouping on a normalized relational database
- **Supply chain domain knowledge** — carrier performance, warehouse capacity, shipment delays, freight routing
- **ETL pipeline** — raw Excel ingested, normalized, and loaded into SQLite across 7 relational tables
- **Python async programming** — asyncio-based MCP client-server communication over stdio transport

---

## How It Works

```
User asks plain English question
        ↓
Claude API receives question + tool definitions
        ↓
Claude decides which tool to call (or writes SQL)
        ↓
MCP client executes tool against SQLite database
        ↓
Raw results returned to Claude
        ↓
Claude generates analyst-quality natural language answer
```

---

## Example Session

```
=== Supply Chain NLP Analytics ===
Ask any question about the logistics data in plain English.

Your question: Which carrier should I avoid for on-time delivery?

  [querying: get_carrier_performance...]

Avoid V444_0 — it has 183 late shipments, accounting for 95%+ of all
late deliveries. V44_3 has a perfect record (0 late shipments across
854 orders) and is the most reliable option.

Your question: Which warehouses are most expensive to operate?

  [querying: get_warehouse_summary...]

PLANT18 is the most expensive at $2.04/unit with only 111 units/day
capacity — poor value. PLANT16 is the bigger concern: $1.92/unit but
457 units/day capacity, making total daily costs significantly high.
Recommend auditing both for consolidation or cost reduction.

Your question: quit
Bye!
```

---

## The Dataset

**Source:** Brunel University London — [Supply Chain Logistics Problem Dataset](https://brunel.figshare.com/articles/dataset/Supply_Chain_Logistics_Problem_Dataset/7558679)  
**Origin:** Real outbound orders from a global microchip producer, as described in the [authors' paper](https://arxiv.org/abs/2001.08102)  
**Size:** 9,215 orders across 7 relational tables

| Table | Rows | Description |
|-------|------|-------------|
| orderlist | 9,215 | Orders, carriers, ports, quantities, delays |
| freightrates | 1,540 | Carrier rates by lane and weight band |
| whcapacities | 19 | Daily order capacity per warehouse |
| whcosts | 19 | Cost per unit per warehouse |
| productsperplant | 2,036 | Warehouse-product support matrix |
| plantports | 22 | Warehouse to shipping port mappings |
| vmicustomers | 14 | Special warehouse-customer restrictions |

---

## MCP Tools

| Tool | What it does |
|------|-------------|
| `get_carrier_performance` | Orders, average delay, and late shipment count per carrier |
| `get_delayed_orders` | Top N orders with worst shipping delays |
| `get_warehouse_summary` | Warehouses with daily capacity and cost per unit |
| `get_top_customers` | Customers ranked by order volume, units, and weight |
| `run_query` | Execute any custom SQL — Claude uses this for ad-hoc questions |

---

## Project Structure

```
logistics-mcp/
├── nlp_client.py    # NLP-to-SQL client — plain English → Claude API → MCP tools → answer
├── client.py        # Direct interactive client — tool menu + custom SQL
├── server.py        # MCP server — 5 supply chain analytics tools
├── load_data.py     # ETL script — Excel to SQLite
├── capacity_check.py  # Warehouse load vs. daily limit, and what reassigning orders would do
├── freight_rate_check.py  # Cost of shipping small orders one at a time vs. combined by customer
├── network_model.py  # Mixed-integer model: which warehouse should share PLANT03's load
├── explore.py       # Schema exploration utility
├── data/
│   ├── supply_chain.db                        # SQLite database (7 tables)
│   └── Supply chain logisitcs problem.xlsx    # Source dataset
└── pyproject.toml
```

---

## Setup

**1. Install uv**
```bash
pip install uv
```

**2. Clone and install dependencies**
```bash
git clone https://github.com/TheArc21/logistics-mcp.git
cd logistics-mcp
uv sync
```

**3. Set your Anthropic API key**
```bash
export ANTHROPIC_API_KEY="sk-ant-..."   # Mac/Linux
$env:ANTHROPIC_API_KEY="sk-ant-..."     # Windows PowerShell
```

**4. Run the NLP client**
```bash
uv run nlp_client.py
```

**Or run the direct tool client (no API key needed)**
```bash
uv run client.py
```

---

## Warehouse Capacity Check

`capacity_check.py` compares each warehouse's orders with its daily limit, then tests how much faster the orders could ship if they were spread across the warehouses allowed to handle them. It needs no API key and no extra packages.

```bash
python capacity_check.py
```

| Result | Value |
|--------|-------|
| Orders assigned to PLANT03 | 8,541 of 9,215 (92.7%) |
| PLANT03 daily limit | 1,013 orders, so 8.4 days of work |
| PLANT03 orders another warehouse could ship | 1,498 (17.5%) |
| Days to ship every order | 9 as assigned, 7 after reassigning |

A warehouse counts as an option only if it stocks the product, is allowed to serve the customer, and has a freight lane for the service level. Even after reassigning, PLANT03 still sets the pace with 7,043 orders, so the next step would be approving more of its products at a second warehouse. The [network model](#warehouse-network-model) below tests that.

**Limits:** the data covers one day of orders (May 26, 2013), the 7 days is a modeled result, and freight and storage costs are not compared. Written with help from Claude.

---

## Freight Rate Check

`freight_rate_check.py` prices every order the main carrier (V444_0) moves door to port from PORT04 to PORT09, then prices the same orders combined by warehouse and customer. It needs no API key and no extra packages.

```bash
python freight_rate_check.py
```

| Result | Value |
|--------|-------|
| Orders paying the minimum charge | 5,458 of 6,184 (88.3%) |
| Freight cost, shipped separately | 11,921.96 |
| Freight cost, combined into 50 loads | 4,917.63 (58.8% lower) |
| Combining only orders for the same product | 5,932.23 (50.2% lower) |

About 95% of the saving comes from no longer paying the minimum charge on small orders. The other 5% comes from reaching the cheaper rate at 100 weight units. Five customers served from PLANT03 make up 52% of the saving, so they would be the place to start.

**Limits:** the data covers one day of orders (May 26, 2013) on one air freight lane. The saving is a modeled result: it assumes same-day orders can wait for each other, and it leaves out handling cost. The dataset does not state a currency. Written with help from Claude.

---

## Warehouse Network Model

`network_model.py` picks which warehouse should be approved to share PLANT03's products. It is a mixed-integer linear program built with [PuLP](https://github.com/coin-or/pulp): it decides which warehouse ships each order and which extra warehouses to approve, at the lowest combined storage and freight cost. It needs no API key, and PuLP is the only extra package.

```bash
uv run --with pulp==3.3.2 network_model.py
```

It takes about a minute. "Today" is 9 days and a modeled cost of 15,719,385.

| Days to ship every order | Warehouses approved | Cost vs. today |
|--------------------------|---------------------|----------------|
| 7 | none, only reassigning orders | -0.8% |
| 6 | PLANT07 | -23.4% |
| 5 | PLANT04 | -15.1% |
| 4 | PLANT01 | -0.5% |
| 3 | PLANT01 and PLANT04 | -14.1% |

PLANT01 is the only single warehouse that gets every order out in 4 days, and no single warehouse can do it in 3. An order can move only to a warehouse that may serve the customer, has room under its daily limit, and has a freight lane no slower than the one used today.

**Stress test:** about three quarters of the 5-day plan's saving comes from moving very large orders to a cheaper warehouse. If orders over 10,000 units stay where they are, it saves 3.8% instead of 15.1%. The 4-day plan still costs slightly less than today (-0.3%).

**Limits:** the data covers one day of orders (May 26, 2013), and these are modeled results. Daily limits count orders, not units. The cost of approving a warehouse is not in the data, and orders are priced one at a time. The dataset does not state a currency. Written with help from Claude.

---

## Key Insights from the Data

- **V444_0** handles 68% of orders but accounts for 95%+ of late shipments — primary reliability risk
- **PORT04** processes 98% of all shipments — extreme concentration and single point of failure
- **PLANT18** is the most expensive warehouse ($2.04/unit) with capacity for only 111 orders/day
- **V44_3** has zero late shipments across 854 orders — most reliable carrier in the network
- **V55555_2** ranks 3rd in order count but ships the most units (1.5M) and heaviest freight (18,717 kg)

---

## Related Project

[news-mcp](https://github.com/TheArc21/news-mcp) — Live news feed MCP server using Google News RSS