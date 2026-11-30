"""Switch the visible candidate indexes without reloading anything.

    python -m tools.set_design final     # recommended design (nhl551/indexes.py FINAL_DESIGN)
    python -m tools.set_design none      # baseline: only primary keys and FK indexes
    python -m tools.set_design idx_pe_type_xy idx_p_name   # exactly these
"""
import sys

from nhl551 import db
from nhl551.indexes import FINAL_DESIGN


def main():
    args = sys.argv[1:] or ["final"]
    names = FINAL_DESIGN if args == ["final"] else [] if args == ["none"] else args
    conn = db.get_conn()
    db.ensure_candidate_indexes(conn, verbose=False)
    db.set_visible_indexes(conn, names)
    for r in db.index_visibility(conn):
        print(f"{r['table_name']:14s} {r['index_name']:26s} {r['is_visible']:4s} ({r['columns']})")


if __name__ == "__main__":
    main()
