"""Native single-site calculation, optional native verification, and local optimization."""
from pathlib import Path
import os, hashlib, csv, json, math, time, subprocess, re, threading, shutil
from bisect import bisect_right
from itertools import product
from collections import OrderedDict
from structures import structure,render,check,number,ELEMENTS,DEFAULT_RADIUS

from widths import WIDTH_LIMITS,identity,resolve

LIMITS=dict(gh=WIDTH_LIMITS,gm=(0,40),ec=(1,90),el=(.1,100),cut=(-40,40),gs=(0,8),shift=(-20,20))
KEYS=dict(gh='Gamma_hole',gm='Gamma_max',ec='Ecent',el='Elarg',cut='E_cut')
def save(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def txt(p,s):p.write_bytes(s.encode('utf-8'))

def revision(folder):
    for name in ('run.log','spectrum_bav.txt'):
        try:
            with (folder/name).open('rb') as f:
                head=f.read(4096).decode('ascii','replace')
        except OSError:continue
        match=re.search(r'(?im)^\s*FDMNES program,?\s+Revision[ :]+([^\r\n]+)',head)
        if match:return match[1].strip()[:120]
    return None


def memory():
    try:
        if os.name=='nt':
            import ctypes
            a=(ctypes.c_ulonglong*8)()
            a[0]=64
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(a)):return round(a[2]/2**30,2)
        else:
            kb=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])
            return round(kb/2**20,2)
    except (OSError,ValueError,TypeError,AttributeError):pass
    return None

def output(s,raw=False):
    lines=[l.strip() for l in s.splitlines() if l.strip()]
    meta=[]
    if raw:
        check(lines and 'E_edge' in lines[0] and len(lines[0])<4096,'需要带 E_edge 文件头的原始 FDMNES 输出')
        meta=[number(x) for x in lines.pop(0).split('=')[0].split()]
        check(len(meta)>=9 and meta[7:9]==[1.,1.] and 0<meta[0]<1e6,'目前支持单一吸收边的原谱')
    check(lines and lines.pop(0).lower().split()==['energy','<xanes>'],'仅支持单一 Energy <xanes> 双列输出，暂不处理偏振多列')
    check(4<=len(lines)<=3500,'谱线点数不完整或超过 3500 点')
    x=[];y=[]
    for line in lines:
        a,b=map(number,line.split())
        check(not x or a>x[-1],'原谱能量必须严格递增')
        x.append(a);y.append(b)
    # Energpho uses absolute eV. Keep the source intact and convert only once.
    if raw and x[0]>0 and x[0]<=meta[0]<=x[-1] and x[0]>meta[0]*.5:
        x=[v-meta[0] for v in x]
    return x,y,meta

def conv_input(p):
    return ('Calculation\nraw.txt\nConv_out\nresult.txt\nConvolution\n'+
            ''.join(k+'\n'+str(p[j])+'\n' for j,k in KEYS.items())+
            ('Gaussian\n'+str(p['gs'])+'\n' if p['gs']>0 else '')+'End\n')

def practice_input():
    return dict(practice=True,name='Pd 练习 · Test-Pd.vasp',
                structure=Path(__file__).with_name('Test-Pd.vasp').read_text(encoding='ascii'),
                options=dict(site=1,edge='K',method='Green',radius=DEFAULT_RADIUS,grid='-15 2 65 5 100'))

class Stopped(Exception):pass
class Job:
    def __init__(self,exe,folder,kind,payload):
        self.exe=exe;self.folder=folder;self.kind=kind;self.payload=payload
        self.abort=threading.Event()
        self.state=dict(id=folder.name,kind=kind,practice=payload.get('practice') is True,status='running',message='准备输入',folder=str(folder),start=time.time(),n=0,total=0)
        self.result=None
    def alive(self):
        if self.abort.is_set():raise Stopped()
    def run(self):
        try:
            if self.kind=='auto':
                from automatic import run_auto
                self.result=run_auto(self)
            else:self.result=self.compute() if self.kind=='run' else self.optimize()
            self.alive()
            save(self.folder/'result.json',self.result)
            self.state.update(status='done',message='已完成',total=self.state['n'])
        except Stopped:self.state.update(status='stopped',message='已停止，未将部分结果用于拟合')
        except Exception as e:
            self.state.update(status='failed',message=(str(e) or type(e).__name__)[:650])
        finally:
            self.state['end']=time.time()
            save(self.folder/'status.json',self.state)
            self.payload=None
    def invoke(self,wd,main=False):
        self.alive()
        with (wd/'run.log').open('wb') as log:
            p=subprocess.Popen([str(self.exe)],cwd=str(wd),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),env=dict(os.environ,OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'),stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            start=time.monotonic()
            try:
                while p.poll() is None:
                    self.alive()
                    if main:
                        raw=wd/'spectrum.txt'
                        if raw.exists():
                            try:
                                with raw.open('rb') as fh:self.state['n']=max(0,sum(1 for _ in fh)-2)
                            except OSError:pass
                        free=memory()
                        if free is not None and free<.35:raise RuntimeError('系统可用内存低于 0.35 GiB，已停止。请减小半径或改用 Green')
                    elif time.monotonic()-start>90:raise RuntimeError('单次卷积超过 90 秒')
                    try:p.wait(timeout=.45 if main else .07)
                    except subprocess.TimeoutExpired:pass
            finally:
                if p.poll() is None:
                    p.terminate()
                    try:p.wait(timeout=4)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
        self.alive()
        err=wd/'fdmnes_error.txt'
        with (wd/'run.log').open('rb') as f:
            f.seek(max(0,os.fstat(f.fileno()).st_size-8192));tail=f.read().decode(errors='replace')
        if p.returncode or (err.exists() and err.stat().st_size>0) or re.search(r'Error in the indata file|The following line is not understood',tail,re.I):
            with (err if err.exists() else wd/'run.log').open('rb') as fh:
                fh.seek(max(0,os.fstat(fh.fileno()).st_size-480));s=fh.read().decode(errors='replace')
            if 'No_Check_Digit' in s or 'Per_atom' in s:raise RuntimeError('FDMNES 拒绝了 2026 年新增关键词。请核对本次输入文件及 run.log。')
            raise RuntimeError('FDMNES 运行异常，请查阅 run.log。'+s)
    def compute(self):
        wd=self.folder;obj=self.payload
        a=render(structure(obj['structure']),obj['options'])
        self.state.update(total=a['n'],message='%s %s · %s · R %g Å'%(a['symbol'],a['edge'],a['method'],a['radius']))
        txt(wd/'structure.txt',obj['structure']);save(wd/'settings.json',dict(name=obj['name'],options=obj['options']))
        txt(wd/'input.txt',a['input']);txt(wd/'fdmfile.txt','1\ninput.txt\n')
        free=memory()
        check(free is None or free>=(1.5 if a['method']=='FDM' else .6),'当前可用内存不足，请先释放内存')
        self.invoke(wd,True)
        raw=wd/'spectrum.txt'
        check(raw.exists(),'缺少 spectrum.txt，请检查 run.log 与输出位点')
        source=raw.read_text(encoding='ascii')
        x,y,m=output(source,True)
        check(len(x)==a['n'] and abs(x[0]-a['start'])<.01 and abs(x[-1]-a['end'])<.01,'输出能区或点数不全，请查看原谱，未自动拟合')
        check(identity(m)==(a['symbol'],a['edge']),'原谱的元素或吸收边与计算设置不一致')
        gh=None
        bav=wd/'spectrum_bav.txt'
        if bav.exists():
            with bav.open('r',errors='replace') as f:
                for line in f:
                    if obj['options'].get('SCF') and 'calculation has not converged' in line.lower():raise RuntimeError('SCF 未收敛，已保留结果，请检查 spectrum_bav.txt')
                    if 'Gamma_hole' in line:
                        r=re.search(r'Gamma_hole\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)',line)
                        if r:gh=float(r[1].replace('D','E').replace('d','e'))
        gh,width_source=resolve(m,gh)
        self.state['n']=len(x)
        version=revision(wd)
        original=obj.get('structure_bytes') or obj['structure'].encode('utf8')
        origin=dict(name=obj['name'],engine=self.exe.name,revision=version,
                    options=obj['options'],structure_sha256=hashlib.sha256(original).hexdigest(),
                    input_sha256=hashlib.sha256(a['input'].encode('ascii')).hexdigest(),
                    raw_sha256=hashlib.sha256(source.encode('ascii')).hexdigest())
        save(wd/'provenance.json',origin)
        answer=dict(engine_version=version,origin=origin,structure_input=a['input'],raw=source,name=str(obj['name'])[:120]+' · '+a['symbol']+str(a['site'])+' '+a['edge'],gh=gh,width_source=width_source,edge=m[0],n=len(x))
        if obj.get('practice') is True:
            self.state.update(message='生成 Pd 练习目标谱')
            demo=wd/'synthetic'
            demo.mkdir()
            params=dict(gh=gh,gm=14,ec=30,el=30,cut=m[6],gs=0,shift=2)
            helper=Job(self.exe,demo,'convolve',dict(raw=source,params=params))
            helper.abort=self.abort
            v=helper.manual()['y']
            target=dict(x=[t+m[0]+params['shift'] for t in x],y=v,name='Pd 练习 · 模拟目标谱')
            save(demo/'known_params.json',params)
            txt(demo/'synthetic.csv','Energy_eV,Synthetic\n'+''.join(f'{t},{u}\n' for t,u in zip(target['x'],v)))
            answer['practice']=target
        return answer
    def convolve(self,p,grid):
        wd=self.folder
        result=wd/'result.txt'
        result.unlink(missing_ok=True)
        txt(wd/'conv.txt',conv_input(p))
        self.invoke(wd)
        check(result.exists(),'原生独立卷积未输出 result.txt')
        s=result.read_text(encoding='ascii')
        xx,yy,_=output(s)
        check(len(xx)==len(grid),'卷积后能量点数发生变化')
        if not all(abs(a-b)<.002 for a,b in zip(xx,grid)):
            _,_,m=output((wd/'raw.txt').read_text(encoding='ascii'),True)
            check(all(abs(a-b-m[0])<.02 for a,b in zip(xx,grid)),'卷积后能量网格发生变化，已停止对比')
        return yy,s
    def manual(self):
        source=self.payload['raw']
        check(source.isascii() and len(source)<1500000,'需要原始单边文本输出')
        x,_,_=output(source,True)
        p={k:number(self.payload['params'][k]) for k in LIMITS}
        for k,(a,b) in LIMITS.items():
            check(a<=p[k]<=b,k+' 超出许可范围')
        check(p['cut']<x[-1],'E_cut 必须低于原谱末端')
        txt(self.folder/'raw.txt',source)
        txt(self.folder/'fdmfile.txt','1\nconv.txt\n')
        y,s=self.convolve(p,x)
        return dict(engine_version=revision(self.folder),y=y,input=conv_input(p),output=s,backend='native',native_calls=1)
    def optimize(self):
        obj=self.payload;wd=self.folder
        source=obj['raw']
        check(source.isascii() and len(source)<1500000,'需要原始单边文本输出')
        x,y,m=output(source,True)
        grid=x;x=[v+m[0] for v in grid];exp=obj['exp']
        ex=list(map(number,exp['x']));ey=list(map(number,exp['y']))
        check(len(ex)==len(ey) and 8<=len(ex)<=12000 and all(a<b for a,b in zip(ex,ex[1:])),'实验点数或顺序异常')
        lo,hi=map(number,obj['window'])
        check(ex[0]<=lo<hi<=ex[-1],'固定能窗超出实验谱范围')
        use=[(a,b) for a,b in zip(ex,ey) if lo<=a<=hi]
        check(len(use)>=8,'固定能窗内需要至少 8 个实验点')
        u,v=zip(*use);span=max(v)-min(v);den=sum(t*t for t in v)
        check(span>1e-9 and den>0,'实验信号没有有效变化')
        p={k:number(obj['params'][k]) for k in LIMITS}
        bounds={k:list(map(number,r)) for k,r in obj['bounds'].items()}
        check(bounds and bounds.keys()<=LIMITS.keys(),'至少勾选一个搜索参数')
        for k,(a,b) in LIMITS.items():
            check(a<=p[k]<=b,k+' 初值超出许可范围')
            if k in bounds:
                l,h=bounds[k];check(a<=l<=p[k]<=h<=b and l<h,k+' 搜索范围须包含当前值并在许可范围内')
        sl,sh=bounds.get('shift',[p['shift']]*2)
        check(x[0]+sh<=lo+1e-8 and x[-1]+sl>=hi-1e-8,'平移后不能完整覆盖能窗，请缩小能窗或平移范围')
        check(bounds.get('cut',[0,p['cut']])[1]<x[-1]-m[0],'E_cut 不能高于原谱末端')
        rounds=int(obj.get('rounds',2));check(rounds in (1,2,3),'请选择 1 至 3 轮')
        txt(wd/'raw.txt',source);save(wd/'request.json',{k:v for k,v in obj.items() if k!='raw'})
        txt(wd/'fdmfile.txt','1\nconv.txt\n')
        from quickconv import Kernel,preview_text
        kernel=Kernel(source)
        seen=set();rows=[];interpolation_cache=OrderedDict()
        self.state.update(message='本地快速搜索 · 初始参数',total=1+rounds*len(bounds)*5)
        def local(q):
            self.alive()
            return kernel.curve(q)
        def score(q):
            self.alive()
            ident=tuple(q[k] for k in LIMITS)
            if ident in seen:return
            seen.add(ident)
            z=local(q);shift=q['shift']
            if shift not in interpolation_cache:
                mapping=[]
                for e in u:
                    a=e-shift
                    i=max(0,min(len(x)-2,bisect_right(x,a)-1))
                    mapping.append((i,(a-x[i])/(x[i+1]-x[i])))
                interpolation_cache[shift]=mapping
                if len(interpolation_cache)>48:interpolation_cache.popitem(last=False)
            else:interpolation_cache.move_to_end(shift)
            vals=[z[i]+(z[i+1]-z[i])*t for i,t in interpolation_cache[shift]]
            s=max(0.,sum(a*b for a,b in zip(v,vals))/max(sum(b*b for b in vals),1e-300))
            check(math.isfinite(s),'强度缩放无效，请核对实验归一化或输入列')
            ss=sum((s*b-a)**2 for a,b in zip(v,vals))
            row=dict(nrmse=100*math.sqrt(ss/len(u))/span,R=ss/den,scale=s,**q)
            rows.append(row)
            self.state.update(n=len(rows),best=min(row['nrmse'],self.state.get('best',math.inf)))
        score(p)
        ordered=[k for k in ['shift','gm','ec','el','cut','gh','gs'] if k in bounds]
        def best():return min(rows,key=lambda r:r['nrmse'])
        def values(k,r,c):
            low,high=bounds[k]
            width=(high-low)/4**r
            a,b=(low,high) if r==0 else (max(low,c-width),min(high,c+width))
            steps=20 if k=='shift' else 4
            return sorted({c,*[round(a+(b-a)*j/steps,9) for j in range(steps+1)]})
        # Sweep shift and Gaussian jointly, and group a third width when possible.
        # With more variables, alternate blocks to limit the number of candidates.
        def ordering(k):return 2 if k=='shift' else 1 if k=='gs' else 0
        physical=[k for k in ordered if k in KEYS]
        extras=[k for k in ('gs','shift') if k in ordered]
        blocks=[sorted(ordered,key=ordering)] if len(ordered)<=3 else [[k]+extras for k in physical]
        self.state['total']=1+rounds*sum(math.prod(22 if k=='shift' else 6 for k in block) for block in blocks)
        for r in range(rounds):
            for block in blocks:
                center={a:best()[a] for a in LIMITS}
                axes=[values(k,r,center[k]) for k in block]
                self.state['message']='本地搜索 第 %d/%d 轮 · %s'%(r+1,rounds,' × '.join(KEYS.get(k,'Gaussian' if k=='gs' else 'ΔE') for k in block))
                for point in product(*axes):
                    q=dict(center);q.update(zip(block,point));score(q)
        ans=best()
        check(ans['scale']>0,'没有可用的正强度缩放，请检查实验谱列和归一化')
        final={k:ans[k] for k in LIMITS}
        yy=local(final);s=preview_text(grid,yy)
        txt(wd/'conv.txt',conv_input(final));txt(wd/'preview_local.txt',s)
        # conv.txt is provided for optional, independently reproducible native verification.
        # No FDMNES subprocess is started anywhere in this search.
        save(wd/'settings.json',dict(width_source=obj.get('width_source','manual'),params=dict(final,auto=True),backend='local',native_calls=0,comparisonWindow=[lo,hi],scale=ans['scale'],experiment=exp.get('name')))
        with (wd/'ranking.csv').open('w',newline='',encoding='utf-8-sig') as file:
            w=csv.DictWriter(file,fieldnames=list(ans));w.writeheader();w.writerows(sorted(rows,key=lambda r:r['nrmse']))
        z=yy
        from model import csv_data,compare,Spectrum
        comparison=compare(Spectrum(exp.get('name'),ex,ey),Spectrum('raw.txt',x,y),z,final,(lo,hi))
        (wd/'comparison_local.csv').write_text(csv_data(comparison,final,'local',
            obj.get('width_source','manual'),exp.get('name'),obj.get('theory_name','raw.txt'),
            obj.get('practice',False)),encoding='utf-8-sig',newline='')
        def peak(xx,zz):
            ids=[i for i,a in enumerate(xx) if max(lo,m[0]+10)<=a<=min(hi,m[0]+42)]
            if len(ids)<3:return None
            i=max(ids,key=zz.__getitem__)
            return xx[i] if i not in (ids[0],ids[-1]) and zz[i]>max(zz[i-1],zz[i+1]) else None
        xp=peak(u,v);tp=peak([a+ans['shift'] for a in x],z)
        return dict(best=ans,quick=obj.get('quick',False),width_source=obj.get('width_source','manual'),initial=rows[0],params=final,window=[lo,hi],local=yy,initialLocal=local(p),input=conv_input(final),output=s,initialInput=conv_input(p),initialOutput=preview_text(grid,local(p)),count=len(rows),calls=0,backend='local',points=len(u),
                    near_boundary=[k for k,(a,b) in bounds.items() if 1e-7<=min(abs(ans[k]-a),abs(ans[k]-b))<.01*(b-a)],
                    boundary=[k for k,(a,b) in bounds.items() if min(abs(ans[k]-a),abs(ans[k]-b))<1e-7],
                    expPeak=xp,theoryPeak=tp,top=sorted(rows,key=lambda r:r['nrmse'])[:5])

