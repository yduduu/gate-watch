"""Simulated V380 camera: checks the login and sends encrypted video."""
import socket,struct,subprocess,sys,threading,time,re
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
codec,ver,media,mode,hdr,port=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),sys.argv[4],int(sys.argv[5]),int(sys.argv[6])
enc={"h264":["-c:v","libx264","-bf","0"],"hevc":["-c:v","libx265","-x265-params","log-level=none:bframes=0:keyint=10:repeat-headers=1"]}[codec]
raw=subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","testsrc=size=640x720:rate=10","-t","3",*enc,"-g","10","-pix_fmt","yuv420p","-bsf:v",("h264" if codec=="h264" else "hevc")+"_metadata=aud=insert","-f",codec,"-"],stdout=subprocess.PIPE,check=True).stdout
aud=b"\0\0\0\1\x09" if codec=="h264" else b"\0\0\0\1\x46\x01"
frames=[aud+x for x in raw.split(aud)[1:]]
def isk(f): 
    n=[x[0] for x in re.split(b"\0\0\1",f)[1:]]
    return any((x&31)==5 for x in n) if codec=="h264" else any((x>>1)&63 in(19,20) for x in n)
def E(k,d,dec=False):
    c=Cipher(algorithms.AES(k),modes.ECB()); c=c.decryptor() if dec else c.encryptor(); return c.update(d)+c.finalize()
T=0x1234ABCD; K=struct.pack("<I",T)+bytes.fromhex("5c79142c46238161f00d8082"); PW=b"p@ss 1"
def lock(d):
    d=bytearray(d)
    if mode=="full": n=len(d)//16*16; d[:n]=E(K,bytes(d[:n]))
    if mode=="part":
        for i in range(0,len(d)-63,80): d[i:i+64]=E(K,bytes(d[i:i+64]))
    return bytes(d)
def rx(c,n):
    b=b""
    while len(b)<n:
        x=c.recv(n-len(b))
        if not x: raise OSError
        b+=x
    return b
def h(c):
  try:
    cmd=struct.unpack("<I",rx(c,4))[0]
    if cmd==1167:
        p=b"\0"*4+rx(c,516); rk=p[81:97]; pw=E(b"macrovideo+*#!^@",E(rk,p[97:145],True),True).rstrip(b"\0")
        res=1001 if pw==PW else 1012
        if struct.unpack_from("<I",p,13)[0]!=12345678: res=1018
        if p[49:81].rstrip(b"\0")!=b"admin": res=1011
        r=bytearray(256); struct.pack_into("<III",r,0,1168,res,0); r[12]=ver; struct.pack_into("<I",r,13,T); c.sendall(r); return
    p=b"\0"*4+rx(c,252); assert cmd==301 and struct.unpack_from("<I",p,14)[0]==T
    c.sendall(struct.pack("<IiHII",401,1001,media,640,720)); rx(c,256); assert rx(c,16)[:2]==b"\x01\x21"
    n=0
    while True:
        for f in frames:
            k=isk(f); t={"h264":(1,0),"hevc":(0x29,0x28)}[codec][k]
            full=struct.pack("<IHHQ",n,0,10,n*100).ljust(hdr,b"\0")+lock(f); n+=1
            parts=[full[i:i+1400] for i in range(0,len(full),1400)]
            c.sendall(b"\x7f\x1a"+b"\0"+struct.pack("<HHH",1,0,50)+b"\0"*3+b"a"*50)
            for i,x in enumerate(parts): c.sendall(b"\x7f"+bytes([t,0])+struct.pack("<HHH",len(parts),i,len(x))+b"\0"*3+x)
            time.sleep(.05)
  except (OSError,AssertionError) as e:
    if isinstance(e,AssertionError): print("PROTOCOL ERROR",file=sys.stderr)
  finally: c.close()
s=socket.create_server(("127.0.0.1",port)); print("ready",flush=True)
while True: threading.Thread(target=h,args=(s.accept()[0],),daemon=True).start()
