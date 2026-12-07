"""Run a supplied/student-owned SQL file with a nonzero exit status on failure.
Use only in your teaching DB. DATABASE_URL comes from the environment.
"""
from pathlib import Path
import argparse,os,sys
p=argparse.ArgumentParser();p.add_argument('file',type=Path);a=p.parse_args()
if not os.environ.get('DATABASE_URL'):raise SystemExit('Set DATABASE_URL first.')
import psycopg
try:
 with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True) as c:
  with c.cursor() as cur:
   cur.execute(a.file.read_text(encoding='utf8'),prepare=False)
   while True:
    if cur.description:
     print(' | '.join(x.name for x in cur.description))
     for row in cur.fetchall():print(' | '.join(str(v) for v in row))
    if not cur.nextset():break
except Exception as e:
 print(f'SQL failed ({type(e).__name__}); inspect the statement in your SQL client.',file=sys.stderr);sys.exit(1)
