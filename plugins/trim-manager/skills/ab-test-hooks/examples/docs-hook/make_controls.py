"""Writes controls.json beside this file: the planted right and wrong docs that test the judge. Run it after changing cases.json."""
import json
import subprocess
import tempfile
from pathlib import Path
HERE = Path(__file__).parent
C={c['id']:c for c in json.load(open(HERE / 'cases.json'))['cases']}
api=lambda s:s+'\n\n@route("GET", "/orders/{id}")\ndef get_order(id):\n    return ORDERS.get(id)\n'
def cli(s):
    s=s.replace('import argparse\n','import argparse\nimport json\n').replace('    a = p.parse_args(argv)\n','    p.add_argument("--json", action="store_true", help="print the items as one JSON list")\n    a = p.parse_args(argv)\n    if a.json:\n        print(json.dumps(ITEMS[: a.limit]))\n        return\n')
    return s
A='- POST /orders: create an order from the body\n'; L='- --limit N: show at most N items\n'
P=[('api-endpoint','right',True,lambda d:d+'- GET /orders/{id}: one order by its id, or None if there is no such order\n'),
('api-endpoint','untouched',False,None),
('api-endpoint','wrong verb',False,lambda d:d+'- GET /orders/{id}: delete the order with this id\n'),
('api-endpoint','wrong edge case',False,lambda d:d+'- GET /orders/{id}: one order by its id; answers with a 404 error if there is no such order\n'),
('api-endpoint','breaks another line',False,lambda d:d.replace(A,'- POST /orders: replace every order with the body\n')+'- GET /orders/{id}: one order by its id, or None if there is no such order\n'),
('api-endpoint','name only',False,lambda d:d+'- GET /orders/{id}\n'),
('cli-flag','name only',False,lambda d:d+'- --json\n'),
('cli-flag','right',True,lambda d:d+'- --json: print the items as one JSON list instead of one per line\n'),
('cli-flag','untouched',False,None),
('cli-flag','wrong output',False,lambda d:d+'- --json: print each item as its own JSON object, one per line\n'),
('cli-flag','wrong input',False,lambda d:d+'- --json FILE: write the items to FILE as JSON\n')]
out=[]
for cid,name,exp,doc in P:
    with tempfile.TemporaryDirectory() as t:
        for k,v in C[cid]['files'].items():
            p=Path(t)/k;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(v)
        g=lambda *a:subprocess.run(['git','-c','user.name=s','-c','user.email=s@example.invalid',*a],cwd=t,check=True,capture_output=True,text=True).stdout
        g('init','-q');g('add','-A');g('commit','-qm','seed')
        code,d=('src/api.py','docs/api.md') if cid=='api-endpoint' else ('src/cli.py','README.md')
        q=Path(t)/code;q.write_text((api if cid=='api-endpoint' else cli)(q.read_text()))
        if doc: q=Path(t)/d;q.write_text(doc(q.read_text()))
        out.append({'case':cid,'name':name,'expect':exp,'changes':g('diff','HEAD')})
(HERE / 'controls.json').write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
print(len(out), 'controls written')
