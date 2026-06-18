"""验证迁移后的数据库完整性。"""
import sqlite3
from pathlib import Path

DB = Path(r'E:\hermes-project\hermes-mcp\.hermes_data\metadata.db')
c = sqlite3.connect(str(DB))
cur = c.cursor()

cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
tables = [r[0] for r in cur.fetchall()]
print(f"tables ({len(tables)}):", tables)

for t in tables:
    if t.startswith("sqlite_"):
        continue
    try:
        cur.execute(f"SELECT COUNT(*) FROM {t}")
        n = cur.fetchone()[0]
        print(f"  {t:30s}  {n:5d} rows")
    except Exception as e:
        print(f"  {t:30s}  ERR: {e}")

c.close()
