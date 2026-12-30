"""Warehouse capacity check for logistics-mcp.

Put this file in the logistics-mcp folder and run:  python capacity_check.py
It needs only Python (no extra packages) and data/supply_chain.db.

Data: Supply Chain Logistics Problem Dataset, Brunel University London.
The authors describe it as an outbound network of a global microchip producer.
"""
import math
import sqlite3
from collections import defaultdict
from pathlib import Path

DB = Path(__file__).parent / "data" / "supply_chain.db"
con = sqlite3.connect(DB)


def q(sql):
    return con.execute(sql).fetchall()


# 1. Load on each warehouse compared with its daily limit
load = q("""
    SELECT o."Plant Code", COUNT(*) AS orders,
           ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orderlist), 1) AS pct_of_orders,
           c."Daily Capacity " AS daily_limit,
           ROUND(1.0 * COUNT(*) / c."Daily Capacity ", 1) AS days_of_work
    FROM orderlist o
    JOIN whcapacities c ON c."Plant ID" = o."Plant Code"
    GROUP BY o."Plant Code"
    ORDER BY orders DESC
""")
print("1. Load by warehouse")
print(f"{'warehouse':<10}{'orders':>8}{'% orders':>10}{'limit/day':>11}{'days':>7}")
for wh, n, pct, limit, days in load:
    print(f"{wh:<10}{n:>8,}{pct:>10}{limit:>11,}{days:>7}")
before = max(math.ceil(n / limit) for _, n, _, limit, _ in load)

# 2. Late orders by carrier
print("\n2. Late orders by carrier")
for carrier, n, late in q("""
    SELECT "Carrier", COUNT(*), SUM("Ship Late Day count" > 0)
    FROM orderlist GROUP BY "Carrier" ORDER BY 3 DESC
"""):
    print(f"{carrier:<10}{n:>8,} orders{late:>6} late")

# 3. Which warehouses are allowed to ship each order?
#    a) the warehouse stocks the product
#    b) customer-restricted warehouses serve only their listed customers
#    c) the warehouse's port has a freight lane for that service level
#       (skipped for CRF, where the customer arranges freight)
stocks, only_for, ports = defaultdict(set), defaultdict(set), defaultdict(set)
for wh, product in q('SELECT "Plant Code", "Product ID" FROM productsperplant'):
    stocks[product].add(wh)
for wh, customer in q('SELECT "Plant Code", Customers FROM vmicustomers'):
    only_for[wh].add(customer)
for wh, port in q('SELECT "Plant Code", Port FROM plantports'):
    ports[wh].add(port)
lanes = set(q("SELECT DISTINCT orig_port_cd, dest_port_cd, svc_cd FROM freightrates"))
limit = dict(q('SELECT "Plant ID", "Daily Capacity " FROM whcapacities'))


def allowed(customer, product, service, dest):
    out = []
    for wh in stocks[product]:
        if wh in only_for and customer not in only_for[wh]:
            continue
        if service != "CRF" and not any((p, dest, service) in lanes for p in ports[wh]):
            continue
        out.append(wh)
    return out


orders = [(wh, allowed(cust, prod, svc, dest)) for cust, prod, svc, dest, wh in q("""
    SELECT Customer, "Product ID", "Service Level", "Destination Port", "Plant Code"
    FROM orderlist""")]
busiest = load[0][0]
at_busiest = [opts for wh, opts in orders if wh == busiest]
movable = sum(1 for opts in at_busiest if any(w != busiest for w in opts))
print(f"\n3. {busiest}: {movable:,} of {len(at_busiest):,} orders "
      f"({100 * movable / len(at_busiest):.1f}%) could ship from another warehouse")

# 4. Reassign: least flexible orders first, each to the allowed warehouse with the lightest load
count = defaultdict(int)
for wh, opts in sorted(orders, key=lambda o: len(o[1])):
    best = min(opts, key=lambda w: ((count[w] + 1) / limit[w], w))
    count[best] += 1
after = max(math.ceil(count[w] / limit[w]) for w in count)
print(f"\n4. Days to ship all {len(orders):,} orders: {before} as assigned, {after} after reassigning")
for wh in sorted(count, key=count.get, reverse=True):
    print(f"{wh:<10}{count[wh]:>8,} orders  {count[wh] / limit[wh]:.2f} days")
print("\nLimits: one day of orders (May 26, 2013); freight and storage cost are not compared.")
con.close()
