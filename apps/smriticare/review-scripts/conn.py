import socket, time, sys, http.client
sys.path.insert(0, sys.argv[1])
from smriticare.ai import post_json, SlipError
# listener with a full backlog: connects hang, as with a black-holed address
ls=[]; keep=[]
for i in range(3):
    s=socket.socket(); s.bind((f"127.0.0.{i+2}",0 if not ls else ls[0].getsockname()[1])); s.listen(0); ls.append(s)
port=ls[0].getsockname()[1]
for s in ls:
    for _ in range(3):
        c=socket.socket(); c.setblocking(False)
        try: c.connect(s.getsockname())
        except BlockingIOError: pass
        keep.append(c)
time.sleep(.3)
real=socket.getaddrinfo
socket.getaddrinfo=lambda h,p,*a,**k:[(socket.AF_INET,socket.SOCK_STREAM,6,"",(f"127.0.0.{i+2}",port)) for i in range(3)]
for secs in (2,):
    t=time.monotonic()
    try: post_json("x","/",{},{},deadline=t+secs,port=port,connection=http.client.HTTPConnection)
    except SlipError as e: print("deadline",secs,"s ->",e.kind,"after",round(time.monotonic()-t,1),"s")
