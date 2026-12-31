"""Warehouse network model for logistics-mcp.

Setup (once):  pip install pulp==3.3.2      (PuLP includes the free CBC solver)
Then put this file in the logistics-mcp folder and run:  python network_model.py
It reads data/supply_chain.db, changes nothing, and takes about a minute.

Question: PLANT03 has 93% of the orders and can't keep up. Which warehouse should be
approved to share its products, and what happens to shipping time and cost?

This is a mixed-integer linear program:
  Decisions    ship[order, warehouse]  share of the order that ships from that warehouse
               is_open[warehouse]      1 if the warehouse is approved for PLANT03's products
  Objective    lowest storage cost + freight cost
  Constraints  every order ships, daily limits hold, and only approved warehouses get new products

Data: Supply Chain Logistics Problem Dataset, Brunel University London.
"""
import math
import sqlite3
from collections import defaultdict
from pathlib import Path

import pulp

DB = Path(__file__).parent / "data" / "supply_chain.db"
BUSY = "PLANT03"
BIG_ORDER = 10_000  # units; used in the stress test at the end

con = sqlite3.connect(DB)


def q(sql):
    return con.execute(sql).fetchall()


# 1. Rules and rates
stocks, only_for, ports = defaultdict(set), defaultdict(set), defaultdict(set)
for wh, product in q('SELECT "Plant Code", "Product ID" FROM productsperplant'):
    stocks[wh].add(product)
for wh, customer in q('SELECT "Plant Code", Customers FROM vmicustomers'):
    only_for[wh].add(customer)
for wh, port in q('SELECT "Plant Code", Port FROM plantports'):
    ports[wh].add(port)
limit = dict(q('SELECT "Plant ID", "Daily Capacity " FROM whcapacities'))
unit_cost = dict(q('SELECT WH, "Cost/unit" FROM whcosts'))
rates = defaultdict(list)
for port, service, days, low, high, minimum, rate in q("""
        SELECT orig_port_cd, svc_cd, tpt_day_cnt, minm_wgh_qty, max_wgh_qty, "minimum cost", rate
        FROM freightrates"""):
    rates[port, service].append((days, low, high, minimum, rate))
orders = q("""
    SELECT Customer, "Product ID", "Service Level", TPT, "Unit quantity", Weight, "Plant Code"
    FROM orderlist""")
con.close()


def freight(wh, service, days, weight):
    """Cheapest freight that is no slower than today, or None if there is no such lane."""
    if service == "CRF":  # the customer arranges freight
        return 0.0
    prices = [max(minimum, rate * weight)
              for port in ports[wh]
              for lane_days, low, high, minimum, rate in rates[port, service]
              if lane_days <= days and low <= weight < high + 0.01]
    return min(prices, default=None)


# 2. Price every order at every warehouse that could ship it
#    allowed = the warehouse can ship it now; possible = it could if approved for the product
allowed, possible = [], []
for customer, product, service, days, units, weight, _ in orders:
    now, later = {}, {}
    for wh in limit:
        if wh in only_for and customer not in only_for[wh]:
            continue
        ship_cost = freight(wh, service, days, weight)
        if ship_cost is None:
            continue
        cost = unit_cost[wh] * units + ship_cost
        if product in stocks[wh]:
            now[wh] = cost
        elif product in stocks[BUSY]:
            later[wh] = cost
    allowed.append(now)
    possible.append(later)


today_cost = sum(allowed[i][order[6]] for i, order in enumerate(orders))
today_load = defaultdict(int)
for order in orders:
    today_load[order[6]] += 1
today_days = max(math.ceil(n / limit[wh]) for wh, n in today_load.items())


# 3. The model
def solve(days, new_sites, keep_big_orders=False):
    """Cheapest plan that ships everything in `days` and approves at most `new_sites` warehouses.

    Returns (cost, approved warehouses, orders per warehouse), or None if no plan works.
    """
    model = pulp.LpProblem("network", pulp.LpMinimize)
    is_open = {wh: pulp.LpVariable(f"open_{wh}", cat="Binary") for wh in limit}
    load, new_load, cost = defaultdict(list), defaultdict(list), []

    for i, order in enumerate(orders):
        options = dict(allowed[i])
        if new_sites:
            options.update(possible[i])
        if keep_big_orders and order[4] > BIG_ORDER:
            options = {order[6]: allowed[i][order[6]]}
        ship = {wh: pulp.LpVariable(f"ship_{i}_{wh}", 0, 1) for wh in options}
        model += pulp.lpSum(ship.values()) == 1  # every order ships
        for wh, var in ship.items():
            cost.append(options[wh] * var)
            load[wh].append(var)
            if wh in possible[i]:
                new_load[wh].append(var)

    for wh in limit:
        model += pulp.lpSum(load[wh]) <= days * limit[wh]  # daily limit
        if new_load[wh]:  # new products only at approved warehouses
            model += pulp.lpSum(new_load[wh]) <= days * limit[wh] * is_open[wh]
    model += pulp.lpSum(is_open.values()) <= new_sites
    model.setObjective(pulp.lpSum(cost))

    model.solve(pulp.PULP_CBC_CMD(
        msg=False, options=["preprocess off", "cuts off", "heuristics off"]))
    if pulp.LpStatus[model.status] != "Optimal":
        return None
    approved = [wh for wh in limit if is_open[wh].value() > 0.5]
    plan = {wh: round(sum(var.value() for var in load[wh])) for wh in limit if load[wh]}
    return pulp.value(model.objective), approved, plan


def change(cost):
    return f"{100 * (cost / today_cost - 1):+.1f}%"


# 4. Results
print(f"1. Today: {len(orders):,} orders, {today_load[BUSY]:,} of them at {BUSY}")
print(f"   {today_days} days to ship everything, modeled cost {today_cost:,.0f}")

print("\n2. Cheapest plan for each target")
print(f"   {'days':>4}  {'new sites allowed':<19}{'approve':<20}{'cost':>12}{'vs today':>10}")
results = {}
for days, new_sites in [(6, 0), (7, 0), (3, 1), (4, 1), (5, 1), (6, 1), (3, 2)]:
    result = results[days, new_sites] = solve(days, new_sites)
    if result is None:
        print(f"   {days:>4}  {new_sites:<19}{'no plan can do it':<20}")
    else:
        cost, approved, _ = result
        print(f"   {days:>4}  {new_sites:<19}{' + '.join(approved) or 'none':<20}"
              f"{cost:>12,.0f}{change(cost):>10}")

print("\n3. Orders by warehouse in the 4-day plan")
_, _, plan = results[4, 1]
for wh in sorted(plan, key=plan.get, reverse=True):
    if plan[wh]:
        print(f"   {wh:<9}{plan[wh]:>6,} orders  {plan[wh] / limit[wh]:.2f} days"
              f"  (today {today_load[wh]:,})")

print(f"\n4. Stress test: orders over {BIG_ORDER:,} units stay where they are today")
for days in (4, 5):
    cost, approved, _ = solve(days, 1, keep_big_orders=True)
    print(f"   {days} days with {' + '.join(approved)}: {change(cost)} vs today")

print("\nLimits: one day of orders (May 26, 2013). Daily limits count orders, not units, so a very")
print("large order takes one slot like any other. The cost of approving a warehouse is not in the")
print("data, and orders are priced one at a time. These are modeled results, not real savings.")
