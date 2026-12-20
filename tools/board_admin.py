#!/usr/bin/env python3
"""Operator-only attachment review. Review file visually before approving."""
import argparse,sqlite3
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument("database",type=Path);p.add_argument("action",choices=["pending","review","approve","reject","delete"]);p.add_argument("id",type=int,nargs="?");p.add_argument("--out",type=Path);a=p.parse_args()
if not a.database.is_file():raise SystemExit("Database not found")
with sqlite3.connect(a.database) as db:
    if a.action=="pending":
        for row in db.execute("SELECT posts.id,board,title,length(jpeg) FROM attachments JOIN posts ON posts.id=post_id WHERE approved=0"):print(row)
    elif a.id is None:raise SystemExit("Post ID required")
    elif a.action=="review":
        row=db.execute("SELECT jpeg FROM attachments WHERE post_id=?",(a.id,)).fetchone()
        if not row or not a.out:raise SystemExit("Attachment and --out file required")
        with a.out.open("xb") as f:f.write(row[0])
    elif a.action=="approve":db.execute("UPDATE attachments SET approved=1 WHERE post_id=?",(a.id,))
    elif a.action=="reject":db.execute("DELETE FROM attachments WHERE post_id=?",(a.id,))
    elif a.action=="delete":
        db.execute("DELETE FROM attachments WHERE post_id=?",(a.id,))
        db.execute("DELETE FROM posts WHERE id=?",(a.id,))
