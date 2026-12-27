import os, re, random, html, json
import pytest
from conftest import Browser, text
from test_slip_screen import *
from test_slip_screen import Slip, answers, fields
from smriticare.forms import parse_milli
from smriticare.fmt import milli
SEED=int(os.environ.get("SEED","0")); N=int(os.environ.get("N","40"))
NAMES=["Metformin","Tab. Metformin","metformin ","Amlodipine","मेटफॉर्मिन","<b>X</b> \"q\"","Calcium  D3","A"*120,"Telma 40",None,"Metformin","=1+1","O'Neil & co"]
STR=[None,"500 mg","500mg","850 mg","5 ml","½ tab","१० mg","<i>"]
PAT=[None,"1-0-1","1-0-0","BD","1.0-0-1","0.5-0-0.5","1-1-1-1","0-0-0","SOS","1–0–1","1.5555-0-1","9999999-0-1","सुबह शाम","1-0-1 after food","200-0-0","1.-0-1"]
DUR=[None,"5 days","30","x"*120]
def snap(o): return ([dict(r) for r in o.sql("SELECT * FROM medicines ORDER BY id")],[dict(r) for r in o.sql("SELECT * FROM medicine_events ORDER BY id")],[dict(r) for r in o.sql("SELECT * FROM follow_ups ORDER BY id")],[dict(r) for r in o.sql("SELECT id,person_id,doctor_id,visit_date FROM visits ORDER BY id")])
SK=("id","created_at")
@pytest.mark.parametrize("seed", range(SEED, SEED+N))
def test_random(owner, now, monkeypatch, seed):
    R=random.Random(seed)
    other=owner.add_person("Other"); owner.add_medicine(other,"Metformin",strength="500 mg",morning="1")
    p=owner.add_person("Main"); mids=[]
    for nm in R.sample(["Metformin","Amlodipine","Telma 40","Calcium D3"],R.randint(0,3))+(["Metformin"] if R.random()<.3 else []):
        extra={"dup":"1"} 
        dose=R.choice([{"morning":"1","night":"1"},{"other":"BD","units":"2"},{"other":"BD"},{"morning":"1"},{}])
        st=R.choice(["500 mg","850 mg",""])
        sd=R.choice(["", now.day(-40), now.day(-1), now.day(0)])
        mids.append(owner.add_medicine(p,nm,strength=st,start_date=sd,**dose,**extra))
    if mids and R.random()<.3: owner.stop(mids[0], now.day(0))
    n=R.choice([0,1,2,3,5,12,20])
    draft={"readable":True,"medicines":[{"name":R.choice(NAMES),"strength":R.choice(STR),"pattern":R.choice(PAT),"duration":R.choice(DUR)} for _ in range(n)],
      "follow_up":{"text":R.choice([None,"after 2 weeks","<u>"]),"date":R.choice([None,"2027-02-01","2027-01-03","2020-01-01","2199-12-31"])},"tests":R.sample(["HbA1c","<b>","Xray"*20],R.randint(0,3))}
    from smriticare.ai import check
    draft=check(draft); answers(monkeypatch,draft)
    linked=R.random()<.6
    s=Slip(owner,now,linked=linked,person=p)
    if not n and not linked: return
    raw=owner.get(s.url).get_data(as_text=True)
    if 'name="draft"' not in raw: assert not n and not draft["tests"] and not any(draft["follow_up"].values()); return
    assert " checked" not in raw.replace('value="" checked','')
    vdate=now.day(-1); before=snap(owner)
    # untouched save: never asks about an edited row
    r=owner.post(s.url,{**fields(raw,s.url),"page":"1"}); assert r.status_code==400 and "did not tick" not in text(r), text(r)[-3000:]
    assert snap(owner)==before
    data=fields(r.get_data(as_text=True),s.url); raw=r.get_data(as_text=True)
    for attempt in range(12):
        d=dict(data)
        for i in range(n):
            q=f"slip-{i}-"
            if f'name="{q}tick"' not in raw: continue
            if attempt<2 and R.random()<.5: d[q+"tick"]="1"
            elif attempt>=2 and re.search(rf'href="#f-{q}',raw): d.pop(q+"tick",None); continue
            if d.get(q+"tick") and not d.get(q+"name"): d[q+"name"]=R.choice(["New one","Metformin"])
            if attempt<2 and R.random()<.15: d[q+"strength"]=R.choice(["","850 mg","7 mg"])
            if attempt<2 and R.random()<.15: d[q+"units"]=R.choice(["","2","1"])
            if f"slip-{i}-" and "both" in "" : pass
            opts=[o for o in re.findall(rf'name="{q}choice" value="(\w+)"',raw)]
            if opts and (attempt<2 or not d.get(q+"choice")): d[q+"choice"]=R.choice(opts)
            if f'name="{q}why"' in raw: d[q+"why"]=R.choice(["changed","correct"]); d[q+"date"]=now.day(0) if d[q+"why"]=="changed" or R.random()<.1 else ""
            if f'name="{q}date"' in raw and linked: d[q+"date"]=now.day(0)
        for pre in ["fu-"]+[f"test-{k}-" for k in range(len(draft["tests"]))]:
            if f'name="{pre}tick"' in raw and R.random()<.5: d[pre+"tick"]="1"
            if f'name="{pre}by"' in raw and R.random()<.7: d[pre+"by"]=now.day(5)
        if not linked and 'name="doctor"' in raw: d["doctor"]=R.choice(["","new"]); d["doctor_name"]="Dr Picked" if d["doctor"] else ""
        r=owner.post(s.url,{**d,"page":"1"}); assert r.status_code in (303,400,409),(seed,r.status_code)
        after=snap(owner)
        if r.status_code!=303:
            assert after==before
            if attempt==11: print("WHY",re.findall(r'field-error[^>]*>([^<]+)',r.get_data(as_text=True))[:4])
            raw=r.get_data(as_text=True); got=fields(raw,s.url)
            for k,v in d.items():
                if k in("form_key","csrf") or k.endswith(("choice","date","asked","why")) or "seen" in k: continue
                if v.strip(): assert got.get(k,"").strip()==re.sub(r"\s"," ",v).strip(),(seed,k,v,got.get(k))
            data=got; continue
        check_saved(before,after,d,draft,linked,vdate,p,s,seed,n); return
    print("GAVEUP",seed)
def fl(x): return x or None
def check_saved(b,a,d,draft,linked,vdate,p,s,seed,n):
    bm={m["id"]:m for m in b[0]}; am={m["id"]:m for m in a[0]}; ev=a[1][len(b[1]):]; assert a[1][:len(b[1])]==b[1]
    rows=[i for i in range(n) if d.get(f"slip-{i}-tick")]
    changed={}; new=[]
    for i in rows:
        g=lambda f:(d.get(f"slip-{i}-{f}") or "").strip()
        boxes=[g(x) for x in("morning","afternoon","night")]
        pat="-".join(milli(parse_milli(x or "0")) for x in boxes) if any(boxes) and any(parse_milli(x or "0") for x in boxes) else fl(g("other"))
        num=pat and re.fullmatch(r"[0-9]+(\.[0-9]+)?(-[0-9]+(\.[0-9]+)?){2,3}",pat)
        units=parse_milli(g("units")) if g("units") else (sum(parse_milli(x) for x in pat.split("-")) if num else None)
        c=g("choice")
        if c.isdigit():
            m=bm[int(c)]; e=dict(m); assert m["person_id"]==p and m["status"]=="current"
            e["strength"]=fl(g("strength")) or m["strength"]
            if pat: e["pattern"],e["units_milli"]=pat,units
            elif any(boxes): e["pattern"],e["units_milli"]=None,units; print("ZEROWIPE")
            elif g("units"): e["units_milli"]=units
            if not linked and g("why")=="changed" and d.get("doctor")=="new": e["prescriber"]="Dr Picked"
            changed[m["id"]]=(e,i)
        else: new.append((i,dict(name=g("name"),strength=fl(g("strength")),pattern=pat,units_milli=units,status="current",person_id=p,purpose=None,stock_milli=None,
              prescriber="Dr Sudha Menon" if linked else ("Dr Picked" if d.get("doctor")=="new" else None),start_date=vdate if linked else fl(g("start_date")))))
    for i,m in bm.items():
        if i in changed:
            e=changed[i][0]
            for k in e:
                if not k.startswith("stock"): assert am[i][k]==e[k],(seed,i,k,am[i][k],e[k])
        else: assert am[i]==m,(seed,i)
    added=[m for i,m in am.items() if i not in bm]; assert len(added)==len(new),(seed,)
    for (i,e),m in zip(new,added):
        for k,v in e.items(): assert m[k]==v,(seed,i,k,m[k],v)
    assert len(ev)==len(rows)
    for e in ev:
        assert e["source"]=="photo" and e["recorded_by"]=="Meera" and e["visit_id"]==(s.visit if linked else None)
        if e["medicine_id"] in changed:
            i=changed[e["medicine_id"]][1]; g=lambda f:(d.get(f"slip-{i}-{f}") or "").strip()
            assert e["kind"]==("changed" if linked or g("why")=="changed" else "corrected")
            assert e["event_date"]==((g("date") or vdate) if linked else "2027-01-04")
    fu=a[2][len(b[2]):]; vs=a[3][len(b[3]):]; want=[]; nv=0
    for pre in ["fu-"]+[f"test-{k}-" for k in range(len(draft["tests"]))]:
        if linked and d.get(pre+"tick"):
            if pre=="fu-" and d.get("fu-as")=="visit": nv+=1
            else: want.append((draft["tests"][int(pre[5:-1])] if pre!="fu-" else (draft["follow_up"]["text"] or "Follow-up visit"),d[pre+"by"]))
    assert [(f["task"],f["due_date"]) for f in fu]==want and all(f["person_id"]==p for f in fu)
    assert len(vs)==nv and all(v["visit_date"]==draft["follow_up"]["date"] and v["person_id"]==p for v in vs)
    print("SAVEDOK",len(rows),len(changed),len(want),nv)
