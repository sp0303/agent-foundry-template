import subprocess,shutil,sys,concurrent.futures as F
B='/tmp/claude-0/s/236134186299/scratchpad/qa-ai/';PY=sys.executable
M=[("confirm.py",'if values != initial_row(draft["medicines"][i]):','if False:'),
("confirm.py",'if chosen is None or chosen["person_id"] != person_id:','if chosen is None:'),
("confirm.py",'new["start_date"] = visit["visit_date"]','pass'),
("confirm.py",'or medicines.latest_event_id(store, chosen["id"]) != seen','or False'),
("confirm.py",'or when < clock.today().isoformat()','or False'),
("confirm.py",'when <= visit["visit_date"]','when < visit["visit_date"]'),
("confirm.py",'filled["units"] = milli(medicine["units_milli"])','pass'),
("confirm.py",'changed_by=None if visit else prescriber','changed_by=prescriber'),
("confirm.py",'"specialty": visit["specialty"]','"specialty": None'),
("confirm.py",'if values["start_date"]:\n                errors','if False:\n                errors'),
("confirm.py",'        _complete(store, visit_id)','        pass'),
("confirm.py",'if prefix == "fu-" and data.get("fu-as") != kind:','if False:'),
("slip.py",'if not g.store.use_form(form_key(data)):','g.store.use_form(form_key(data))\n            if False:'),
("slip.py",'refund = (day, month)  # nothing was sent','pass'),
("slip.py",'except RecordsFull:','except ZeroDivisionError:'),
("store.py",'"AND status=\'unconfirmed\' AND started_at > :old"','"AND status=\'unconfirmed\' AND :old=:old"'),
("store.py",'if used and used["reads"] >= family_limit:','if used and used["reads"] > family_limit:'),
("ai/photo.py",'flat.info.clear()','pass'),
("ai/accuracy.py",'done >= MIN_SLIPS and','len(slips) >= MIN_SLIPS and'),
("cli.py",'conn.execute("DELETE FROM slip_reads")','pass')]
def go(i):
    f,a,b=M[i];d=f'{B}m{i}';shutil.rmtree(d,ignore_errors=True);shutil.copytree(B+'snap/apps/smriticare',d)
    p=f'{d}/smriticare/{f}';s=open(p).read()
    if s.count(a)<1:return i,f,a[:60],'NOT APPLIED'
    open(p,'w').write(s.replace(a,b,1))
    r=subprocess.run([PY,'-m','pytest','-q','-x','--no-header','-p','no:cacheprovider','tests/test_slip.py','tests/test_slip_operator.py','tests/test_slip_screen.py'],cwd=d,capture_output=True,text=True)
    shutil.rmtree(d);return i,f,a[:60].replace('\n',' '),'killed' if r.returncode else 'SURVIVED'
with F.ThreadPoolExecutor(4) as x:
    for r in x.map(go,range(len(M))):print(*r,sep=' | ')
