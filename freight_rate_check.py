"""Freight rate check for logistics-mcp.

Put this file in the logistics-mcp folder and run:  python freight_rate_check.py
It needs only Python (no extra packages) and data/supply_chain.db.

Question: how much of the main carrier's freight cost comes from shipping
small orders one at a time, and what would combining them by customer save?

Data: Supply Chain Logistics Problem Dataset, Brunel University London.
"""
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "data" / "supply_chain.db"
con = sqlite3.connect(DB)


def q(sql):
    return con.execute(sql).fetchall()


# The rate table lists a price per unit of weight for each weight band, plus a minimum charge.
# Each band starts at its own minimum weight and ends where the next band starts.
# TEMP views disappear when the script ends, so the database file is not changed.
con.execute("""
    CREATE TEMP VIEW bands AS
    SELECT minm_wgh_qty AS wt_from,
           LEAD(minm_wgh_qty, 1, 1e9) OVER (ORDER BY minm_wgh_qty) AS wt_to,
           "minimum cost" AS min_charge,
           rate
    FROM freightrates
    WHERE Carrier = 'V444_0' AND orig_port_cd = 'PORT04' AND dest_port_cd = 'PORT09'
      AND svc_cd = 'DTP' AND tpt_day_cnt = 2
""")

# Price every order on its own: the larger of (weight x rate) and the minimum charge.
con.execute("""
    CREATE TEMP VIEW priced AS
    SELECT o."Plant Code" AS warehouse, o.Customer AS customer,
           o."Product ID" AS product, o.Weight AS weight,
           o.Weight * b.rate AS weight_cost,
           MAX(o.Weight * b.rate, b.min_charge) AS charge,
           o.Weight * b.rate <= b.min_charge AS at_minimum
    FROM orderlist o
    JOIN bands b ON o.Weight >= b.wt_from AND o.Weight < b.wt_to
    WHERE o.Carrier = 'V444_0' AND o."Origin Port" = 'PORT04'
      AND o."Destination Port" = 'PORT09' AND o."Service Level" = 'DTP'
""")


def combined(keys):
    """Combine orders that share the same keys into one load, then price each load."""
    return f"""
        SELECT g.*, MAX(g.weight * b.rate, b.min_charge) AS combined_cost
        FROM (SELECT {keys}, COUNT(*) AS orders, SUM(weight) AS weight,
                     SUM(charge) AS separate_cost
              FROM priced GROUP BY {keys}) g
        JOIN bands b ON g.weight >= b.wt_from AND g.weight < b.wt_to
    """


# 1. How many orders are too small to clear the minimum charge?
orders, at_min, separate, weight_cost = q("""
    SELECT COUNT(*), SUM(at_minimum), SUM(charge), SUM(weight_cost) FROM priced""")[0]
min_charge, rate = q("SELECT min_charge, rate FROM bands ORDER BY wt_from LIMIT 1")[0]
print("1. Orders priced one at a time (carrier V444_0, PORT04 to PORT09, door to port)")
print(f"   {at_min:,} of {orders:,} orders ({100 * at_min / orders:.1f}%) pay the minimum charge")
print(f"   An order must weigh about {min_charge / rate:.0f} units to clear it")
print(f"   Total freight cost: {separate:,.2f}")

# 2. Combine the orders each warehouse sends to the same customer
loads, together = q(f"SELECT COUNT(*), SUM(combined_cost) FROM ({combined('warehouse, customer')})")[0]
saving = separate - together
print("\n2. Same orders combined by warehouse and customer")
print(f"   {orders:,} shipments become {loads} loads")
print(f"   Total freight cost: {together:,.2f}, or {100 * saving / separate:.1f}% lower")

# 3. Where does the saving come from?
from_minimum = separate - weight_cost
print("\n3. Where the saving comes from")
print(f"   No longer paying the minimum on small orders: {100 * from_minimum / saving:.0f}%")
print(f"   Reaching the cheaper rate at 100 units:       {100 * (1 - from_minimum / saving):.0f}%")

# 4. Which customers should go first?
print("\n4. Largest savings by warehouse and customer")
print(f"   {'warehouse':<11}{'customer':<22}{'orders':>7}{'separate':>10}{'combined':>10}{'% of saving':>13}")
running = 0
for wh, cust, n, wt, sep, comb in q(
        combined("warehouse, customer") + " ORDER BY separate_cost - combined_cost DESC LIMIT 5"):
    running += sep - comb
    print(f"   {wh:<11}{cust:<22}{n:>7,}{sep:>10,.2f}{comb:>10,.2f}{100 * (sep - comb) / saving:>12.1f}%")
print(f"   These five make up {100 * running / saving:.0f}% of the saving")

# 5. Stricter test: only combine orders for the same product
strict_loads, strict = q(
    f"SELECT COUNT(*), SUM(combined_cost) FROM ({combined('warehouse, customer, product')})")[0]
print("\n5. Stricter rule: combine only when the product is also the same")
print(f"   {strict_loads:,} loads, cost {strict:,.2f}, or {100 * (1 - strict / separate):.1f}% lower")

print("\nLimits: one day of orders (May 26, 2013) and one air freight lane. This is a modeled")
print("result: it assumes same-day orders can wait for each other, and it leaves out handling cost.")
con.close()
