"""In-process compiled numerical convolution, independent of the FDMNES process."""
import ctypes as c,math,os
from pathlib import Path
from collections import OrderedDict
from engine import output,LIMITS,conv_input
from structures import check,number
LIB=None
def library():
    global LIB
    if LIB is None:
        f=Path(__file__).resolve().with_name('quickconv_core.dll' if os.name=='nt' else 'quickconv_core.so')
        lib=c.CDLL(str(f))
        P=c.POINTER(c.c_double);D=c.c_double
        lib.local_lorentz.argtypes=[c.c_int,P,P,D,D,D,D,D,P]
        lib.local_lorentz.restype=c.c_int
        lib.local_gauss.argtypes=[c.c_int,P,P,D,P];lib.local_gauss.restype=c.c_int
        LIB=lib
    return LIB

def preview_text(grid,y):
    return '    Energy    <xanes>    \n'+''.join(f'{a:15.8g} {b:16.9e}\n' for a,b in zip(grid,y))

class Kernel:
    def __init__(self,raw):
        self.grid,self.y,self.meta=output(raw,True)
        self.n=len(self.grid);self.A=c.c_double*self.n
        self.x=self.A(*self.grid);self.original=self.A(*self.y);self.lib=library()
        self.lcache=OrderedDict();self.cache=OrderedDict()
    @staticmethod
    def put(cache,key,val,limit):
        cache[key]=val;cache.move_to_end(key)
        if len(cache)>limit:cache.popitem(last=False)
    def curve(self,params):
        p={k:number(params[k]) for k in LIMITS}
        for k,(lo,hi) in LIMITS.items():check(lo<=p[k]<=hi,k+' 超出许可范围')
        check(p['cut']<self.grid[-1],'E_cut 必须低于原谱末端')
        main=tuple(p[k] for k in ('gh','gm','ec','el','cut'));key=main+(p['gs'],)
        if key in self.cache:self.cache.move_to_end(key);return self.cache[key]
        if main not in self.lcache:
            a=self.A();code=self.lib.local_lorentz(self.n,self.x,self.original,*main,a)
            check(code==0,'本地洛伦兹卷积失败')
            self.put(self.lcache,main,a,24)
        else:self.lcache.move_to_end(main)
        a=self.lcache[main]
        if p['gs']:
            z=self.A();code=self.lib.local_gauss(self.n,self.x,a,p['gs'],z)
            check(code==0,'本地高斯卷积失败');a=z
        y=list(a);check(all(math.isfinite(v) for v in y),'卷积结果非有限数')
        self.put(self.cache,key,y,48)
        return y
    def result(self,p):
        y=self.curve(p)
        return dict(y=y,input=conv_input(p),output=preview_text(self.grid,y),backend='local',native_calls=0)
