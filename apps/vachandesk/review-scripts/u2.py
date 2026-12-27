from u1 import *
def fl(o,r):
    h=o.w.get(r.location).get_data(as_text=True); i=h.find('<main'); return txt(h[i:])[:330]
def pr(o,u,what,item):
    f=[x for x in forms(o,u) if x[0]==what and x[1]==item]; 
    return fl(o,o.p(f'/items/{item}/{what}',**f[0][2])) if f else None
a=mk(); o=O(a); p=o.proj(); v1=o.ex(p,'2000'); o.v(v1).yes(); pr(o,f'/items/{v1}','billed',v1); aside(o,v1); v2=change(o,v1,'3000'); o.v(v2).yes(); pr(o,f'/items/{v2}','billed',v2)
print('A flash:',pr(o,'/','unbilled',v1)); print('home',o.t('/')[:500])
print('--- note path at this commit: note billed 2000, conf 3000 approved, diff billed. Who offers undo of the note first?')
a=mk(); o=O(a); p=o.proj(); n=o.noted(p,'2000'); c=int(o.p(f'/items/{n}/confirm').location.split('/')[-1]); pr(o,f'/items/{n}','billed',n); o.p(f'/items/{c}/edit',title='c',price='3000',extra_days='0',do='send'); o.v(c).yes(); pr(o,f'/items/{c}','billed',c)
print({u:forms(o,u) for u in('/',f'/projects/{p}',f'/items/{n}',f'/items/{c}')}, o.sql('select id,item_id from billings'))
print('--- C flash, after set aside the note undone first'); aside(o,c); print(pr(o,f'/items/{n}','unbilled',n)); print(warn(o,'/'),o.w.get('/unbilled.csv').data.decode())
