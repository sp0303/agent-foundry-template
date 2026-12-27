# one line of work; only buttons on current pages; ledger of what each press really added
from u1 import *
from collections import Counter
random.seed(int(sys.argv[1])); S=Counter(); ex={}
num=lambda s:int(s.replace('₹','').replace(',',''))
def fr(o,us): return [f for u in us for f in forms(o,u)]
for h in range(int(sys.argv[2])):
    a=mk(); o=O(a); p=o.proj(); noted=h%2; tr=[]; led={}; order=[]; bad_=False
    if noted: n=o.noted(p,'2000'); cur=int(o.p(f'/items/{n}/confirm').location.split('/')[-1]); o.p(f'/items/{cur}/send'); price=2000
    else: n=None; cur=o.ex(p,'2000'); price=2000
    sts='open'
    for z in range(22):
        us=['/',f'/projects/{p}',f'/items/{cur}']+([f'/items/{n}'] if n else [])
        b=fr(o,us); mv=['ans']*3 if sts=='open' else ['aside','aside'] if sts in('yes','no') else ['again']*3
        m=random.choice(mv+['form']*4)
        if m=='ans':
            y=random.random()<.85; v=o.v(cur); (v.yes() if y else v.no('')); sts='yes' if y else 'no'
        elif m=='aside': aside(o,cur); sts='aside'
        elif m=='again':
            np=random.choice([1000,2000,3000,4000]); cur=change(o,cur,str(np)); price=np; sts='open'
        elif b:
            what,i,fl=random.choice(b); before=num(figs(o,p)[1]); m=what+str(i); r=o.p(f'/items/{i}/{what}',**fl); assert r.status_code==303
            ids=dict(o.sql('select item_id,id from billings'))
            if what=='billed': led[i]=int(fl['owed'])//100
            else:
                gone=[k for k in led if k not in ids]; assert len(gone)==1
                if any(ids.get(k,0)>int(fl['billing']) for k in led if k!=gone[0]): bad_=True; S['out-of-order undo']+=1; m+='(!)'
                del led[gone[0]]
                if not led: bad_=False
        else: continue
        tr.append(f'{m}@{price}'); T,U,H_=map(num,figs(o,p)); assert U==H_
        want=price if sts=='yes' else 2000 if n and sts!='no' else 0; assert T==50000+want,(tr,T)
        got=sum(led.values()); true=max(0,want-got); held=n and sts!='yes' and U==0 and true
        k=('after out-of-order undo' if bad_ else 'normal',' held note' if held else '', 'under-offer' if U<true else 'over-offer' if U>true else 'agrees'); S[k]+=1
        if k[2]!='agrees' and k not in ex: ex[k]=(tr[:],f'price {want} really billed {got} offered {U}')
        ws=[num(x.split()[2]) for x in warn(o,'/') if 'set aside' in x]
        if not bad_: assert all(x in led.values() for x in ws),(tr,ws,led)
        elif any(x not in led.values() for x in ws): S['wrong amount in warning']+=1
print(sys.argv[1],dict(S)); [print('  ',k,v) for k,v in ex.items()]
