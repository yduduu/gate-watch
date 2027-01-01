"""Makes every sound of the app from nothing: no recordings, nothing borrowed."""
import numpy as np, wave
from scipy.signal import butter, sosfilt, iirpeak, lfilter
R=22050; rng=np.random.default_rng(7)
T=lambda s: np.arange(int(R*s))/R
curve=lambda t,pts: np.interp(t/t[-1],*zip(*pts))
band=lambda x,a,b,n=2: sosfilt(butter(n,[a,b],'band',fs=R,output='sos'),x)
low=lambda x,f,n=2: sosfilt(butter(n,f,'low',fs=R,output='sos'),x)
def voice(f,tilt=1.0,top=9000):                     # a buzzing throat or squeaker: many harmonics of a moving pitch
    ph=2*np.pi*np.cumsum(f)/R; x=np.zeros_like(f)
    for k in range(1,40): x+=np.sin(k*ph+k*.7)/k**tilt*(np.clip((top-k*f)/1500,0,1))
    return x
def mouth(x,*forms):                                # the shape of the mouth colours the buzz
    y=x*.12
    for f,q,g in forms: b,a=iirpeak(f,q,fs=R); y=y+g*lfilter(b,a,x)
    return y
def save(n,x,peak):
    x=np.concatenate([x,np.zeros(int(.02*R))]); e=int(.003*R); x[:e]*=np.linspace(0,1,e); e=int(.012*R); x[-e-440:-440]*=np.linspace(1,0,e); x[-440:]=0
    x=x/np.abs(x).max()*peak; w=wave.open(f'src/sounds/{n}.wav','wb'); w.setparams((1,2,R,0,'NONE','')); w.writeframes((x*32767).astype('<i2').tobytes()); w.close(); print(n,round(len(x)/R,2),'s')
def mix(*parts):
    n=max(int(s*R)+len(x) for s,x in parts); y=np.zeros(n)
    for s,x in parts: i=int(s*R); y[i:i+len(x)]+=x
    return y
# ---- buttons: a fingertip on glass
def tap(f,d=.05,n=.5): t=T(d); return np.sin(2*np.pi*f*t)*np.exp(-t*150)+np.sin(2*np.pi*f*2.41*t)*np.exp(-t*260)*.35+n*band(rng.normal(size=len(t)),2200,6500)*np.exp(-t*700)
save('tap',tap(1150),.30); save('on',mix((0,tap(900)*.7),(.055,tap(1350))),.32); save('off',mix((0,tap(1250)*.8),(.055,tap(820)*.8)),.28); save('tick',tap(1700,.03,.3),.20)
bell=lambda f,d=.5,s=7: (lambda t: (np.sin(2*np.pi*f*t)+.28*np.sin(2*np.pi*f*2.76*t)*np.exp(-t*14)+.18*np.sin(4*np.pi*f*t)*np.exp(-t*6))*np.exp(-t*s)*np.clip(t/.004,0,1))(T(d))
save('saved',mix((0,bell(784)),(.10,bell(1175)*.9)),.34); save('rec',mix((0,bell(587,.25,14)),(.11,bell(880,.3,12))),.32); save('stop',mix((0,bell(880,.25,14)),(.11,bell(587,.3,12))),.32)
n=lambda d,s,a,b: (lambda t: band(rng.normal(size=len(t)),a,b)*np.exp(-t*s))(T(d))
save('shutter',mix((0,n(.03,170,1500,7000)),(.045,n(.02,260,900,4000)*.5),(.10,n(.05,120,1200,6000)*.8)),.34)
# ---- the screaming chicken: strained "AAAAH", breaking upwards, then the air running back in
t=T(1.15); f=curve(t,[(0,430),(.07,760),(.2,900),(.55,870),(.75,960),(.9,700),(1,420)])*(1+.022*np.sin(2*np.pi*7.5*t)+.012*low(rng.normal(size=len(t)),30)*12)
x=voice(f,.75); x=mouth(x,(1050,4,1.3),(1650,5,1.0),(3100,6,.7)); x=np.tanh(x*.9)*(1+.16*np.sin(2*np.pi*71*t)); x+=.10*band(rng.normal(size=len(t)),1500,6000)
x*=curve(t,[(0,0),(.05,1),(.6,.95),(.85,.7),(1,0)]); t2=T(.26); g=voice(curve(t2,[(0,900),(.5,1500),(1,1150)]),1.3)*curve(t2,[(0,0),(.3,.35),(1,0)]); save('chicken',mix((0,x/np.abs(x).max()),(1.17,g/np.abs(g).max()*.35)),.50)
# ---- squeaky toys: in, and out again
def squeak(lo,hi,d,tilt=1.15): t=T(d); f=curve(t,[(0,lo),(.25,hi),(.7,hi*.93),(1,lo*.9)])*(1+.01*np.sin(2*np.pi*38*t)); x=voice(f,tilt,10000); return band(x,600,8500)*curve(t,[(0,0),(.12,1),(.7,.8),(1,0)])
save('spiky',mix((0,squeak(1350,2350,.15)),(.20,squeak(1250,1900,.19)*.7)),.34); save('bone',mix((0,squeak(720,1180,.20,1.0)),(.25,squeak(640,900,.22,1.0)*.6)),.38)
thud=lambda f,s: (lambda t: np.sin(2*np.pi*np.cumsum(f*(1+1.3*np.exp(-t*60)))/R)*np.exp(-t*s)+.25*band(rng.normal(size=len(t)),500,2500)*np.exp(-t*220))(T(.14))
save('bounce',mix((0,thud(190,32)*.7),(.66,thud(165,30)),(1.11,thud(165,38)*.5),(1.48,thud(165,50)*.2)),.46)
# ---- the birthday cake: a tiny music box, first line of the old song
tune=[(0,784),(.20,784),(.34,880),(.68,784),(1.02,1046.5),(1.36,987.8)]; save('cake',mix(*[(s,bell(f*1.0,.9,5.5)*(.8 if i<2 else 1)) for i,(s,f) in enumerate(tune)]),.34)
# ---- Peewee: a small dog
def bark(p=1,d=.17): 
    t=T(d); f=p*curve(t,[(0,330),(.18,640),(.45,590),(1,270)]); x=voice(f,.85); x=mouth(x,(780,3,1.3),(1500,4,1.0),(2700,5,.5)); x=np.tanh(x*1.2)+.45*band(rng.normal(size=len(t)),500,4500)*curve(t,[(0,1),(.3,.6),(1,.1)])
    return x*curve(t,[(0,0),(.06,1),(.4,.85),(.75,.25),(1,0)])
save('bark',mix((0,bark()),(.27,bark(1.06,.19))),.52)
t=T(.50); f=curve(t,[(0,520),(.3,880),(.55,960),(1,610)])*(1+.012*np.sin(2*np.pi*9*t)); x=low(mouth(voice(f,1.5),(900,3,1),(1900,5,.35)),3800)*curve(t,[(0,0),(.25,.8),(.6,1),(1,0)])
pant=lambda s: n(.13,22,500,3200)*s
save('happy',mix((0,x/np.abs(x).max()),(.56,pant(.9)),(.74,pant(.7)),(.92,pant(.55))),.34)
