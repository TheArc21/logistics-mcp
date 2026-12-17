import sqlite3
from pathlib import Path

conn = sqlite3.connect(Path(__file__).parent / "data" / "supply_chain.db")
cursor = conn.cursor()

tables = ["orderlist", "freightrates", "whcosts", "whcapacities"]
for t in tables:
    cursor.execute(f"PRAGMA table_info({t})")
    cols = [row[1] for row in cursor.fetchall()]
    print(f"\n{t}: {cols}")

conn.close()