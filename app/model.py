"""Spectrum import, parameter settings and comparison shared by desktop frontends."""
from pathlib import Path
from bisect import bisect_right
import hashlib,base64,csv,io,math,re
from engine import output,LIMITS
from widths import WIDTH_LIMITS,resolve
from structures import check,number
from spectra import read_file,numeric
from dataclasses import dataclass

PARAMS=[
 ('shift','ΔE 能量平移',-20,20,.1,0),
 ('gh','Gamma_hole',*WIDTH_LIMITS,.001,1.),
 ('gm','末态展宽 Gamma_max',0,40,.1,10),
 ('ec','Ecent',1,90,.1,30),
 ('el','Elarg',.1,100,.1,30),
 ('cut','E_cut',-40,40,.01,0),
 ('gs','高斯展宽 FWHM',0,8,.05,0)]
def defaults(raw=None,gh=None):
    p={k:v for k,_,_,_,_,v in PARAMS}
    if raw:
        x,y,m=output(raw,True)
        p['cut']=min(40,max(-40,m[6]))
        width,_=resolve(m,gh)
        if width is not None:p['gh']=width
    return p

@dataclass
class Spectrum:
    name:str
    x:list
    y:list
    raw:str|None=None
    meta:dict|None=None

def points_digest(a):
    import json
    return hashlib.sha256(json.dumps([a.x,a.y]).encode()).hexdigest() if a else None


def table(text,name):
    check(not re.match(r'\s*FDMNES\s+program\b',text,re.I) and not re.search(r'_bav(?:[.( _-]|$)',name,re.I),'这是 FDMNES 日志。请选择原谱或 _conv.txt。')
    check('\0' not in text,'无法识别文件编码')
    h=[];rows=[];sep=None;meta=None
    for li in text.splitlines():
        line=li.strip().lstrip('\ufeff')
        if not line:continue
        if re.search(r'=\s*E_edge\b',line,re.I):
            meta=line;continue
        comment=line.startswith(('#','!',';','%','*'))
        line=re.split(r'[#!]',line.lstrip('#!;%* ').strip())[0].strip()
        d=sep or (',' if ',' in line else ';' if ';' in line else '\t' if '\t' in line else None)
        cols=[v.strip().strip('"') for v in line.split(d)]
        if len(cols)<2:continue
        vals=[numeric(v) for v in cols]
        if not comment and vals[0] is not None and any(v is not None for v in vals[1:]):
            if not rows:sep=d
            rows.append(vals)
        elif not rows and (not comment or re.search(r'energy|norm|xanes|^E\b',line,re.I)):
            h=cols
    check(len(rows)>=4,'没有找到光谱数据表（至少 4 行、2 列）')
    count=max(map(len,rows))
    check(2<=count<=512 and len(rows)<=12000,'只读取 2–512 列、最多 12000 个能量点')
    return h+['']*max(0,count-len(h)),rows,meta

def load(path,slot):
    path=Path(path);check(0<path.stat().st_size<=12000000,'仅支持 12 MB 内的非空光谱')
    data=path.read_bytes()
    r=read_file(dict(name=path.name,bytes=base64.b64encode(data).decode(),slot=slot))
    if 'groups' in r:return dict(groups=r['groups'],skipped=r['skipped'],name=path.name)
    text=r['text'];name=r.get('name',path.name)
    if slot=='sim' and not re.search(r'_conv(?:[._( ]|$)|^convolved|^result|^best_native',name,re.I):
        try:
            x,y,m=output(text,True)
        except (ValueError,IndexError):pass
        else:
            return dict(spectrum=Spectrum(path.name,[v+m[0] for v in x],y,text,dict(edge=m[0],z=m[1])),params=r.get('params'),origin=r.get('origin'),window=r.get('window'),native=r.get('native'))
    h,rows,meta=table(text,name)
    i=next((i for i,s in enumerate(h) if re.search(r'^e($|[_ (\[])|energy|能量',s,re.I)),0)
    if slot=='exp':
        i=next((k for k,s in enumerate(h) if re.fullmatch('E_cal_eV',s,re.I)),i)
    pat=r'norm|^Experiment$|^Synthetic$' if slot=='exp' else r'^Theory$|xanes'
    j=next((k for k,s in enumerate(h) if k!=i and re.search(pat,s,re.I)),None)
    if j is None and slot=='exp':j=next((k for k,s in enumerate(h) if k!=i and re.search(r'μ|mu',s,re.I)),None)
    if j is None:j=1 if i==0 else 0
    axis='';unit=h[i].lower().replace('_',' ')
    if re.search(r'ke[vV]',unit):axis='keV'
    elif re.search(r'\bev\b',unit):axis='eV'
    xs=[r[i] for r in rows if len(r)>i and r[i] is not None]
    known=slot=='sim' and (re.search(r'_conv|^result|^best_native',name,re.I) or ('energy' in unit and 'xanes' in h[j].lower()))
    check(xs,'没有有效能量列')
    if known and not axis:
        if min(xs)>100:axis='eV'
        elif min(xs)<=0:axis='相对 eV'
    return dict(name=path.name,sha256=hashlib.sha256(data).hexdigest(),header=h,rows=rows,i=i,j=j,axis=axis,ask=len(h)!=2 or not axis or axis=='相对 eV',hint='已卷积/表格谱仅用于对比；重新卷积需要带 E_edge 的原始双列谱。' if slot=='sim' else '')

def from_table(item,i,j,axis,ref=None):
    check(i!=j and axis in ('eV','keV','相对 eV'),'请选择正确的能量列、强度列及单位')
    if axis=='相对 eV':check(ref is not None and ref>0,'相对能量需要对应原谱的 E_edge')
    pts=[((r[i]*1000 if axis=='keV' else r[i])+(ref if axis=='相对 eV' else 0),r[j]) for r in item['rows'] if max(i,j)<len(r) and r[i] is not None and r[j] is not None]
    check(len(pts)>=4 and all(x>0 for x,y in pts),'能量必须为正的绝对 eV，且至少 4 个点')
    if all(a[0]>=b[0] for a,b in zip(pts,pts[1:])):pts.reverse()
    check(all(a[0]<=b[0] for a,b in zip(pts,pts[1:])),'能量列非单调，请拆分多次扫描')
    meta=dict(item.get('meta') or {},energy_column=i+1,intensity_column=j+1,energy_unit=axis)
    x=[];y=[];i=0
    while i<len(pts):
        j=i+1
        while j<len(pts) and pts[j][0]==pts[i][0]:j+=1
        x.append(pts[i][0]);y.append(sum(t[1] for t in pts[i:j])/(j-i));i=j
    check(len(x)>=4,'有效能量点不足')
    return Spectrum(item['name'],x,y,meta=meta)

def from_group(item,index,energy,y):
    g=item['groups'][index]
    check(energy in (0,1) and y in range(2,len(g['header'])),'请选择工程的能量与强度列')
    return from_table(dict(name=item['name']+' · '+g['label'],rows=g['rows'],meta=dict(label=g['label'],e0=g['e0'],shift=g['shift'] if energy==1 else 0,mode=g['header'][y],detail=g['detail'])),energy,y,'eV')

def interpolation(x,y,q):
    if q<x[0]-1e-8 or q>x[-1]+1e-8:return None
    i=max(0,min(len(x)-2,bisect_right(x,q)-1))
    return y[i]+(y[i+1]-y[i])*(q-x[i])/(x[i+1]-x[i])

def compare(exp,sim,ys,p,window=None,scale=True,project_span=None):
    x=[q+p['shift'] for q in sim.x]
    lo,hi=window or (max(exp.x[0],x[0]),min(exp.x[-1],x[-1]))
    pts=[]
    for e,v in zip(exp.x,exp.y):
        if lo<=e<=hi:
            z=interpolation(x,ys,e)
            if z is not None:pts.append((e,v,z))
    if len(pts)<4:return None
    a,b,c=zip(*pts)
    s=max(0,sum(j*k for j,k in zip(b,c))/max(sum(k*k for k in c),1e-300)) if scale else 1.
    offset=0.
    if project_span and scale:
        # Preserve the intensity convention only when reopening older saved curves.
        av=sum(b)/len(b);mid=sum(c)/len(c)
        den=sum((z-mid)**2 for z in c)
        if den<=1e-30:return None
        s=sum((t-av)*(z-mid) for t,z in zip(b,c))/den
        if not 0<s<math.inf:return None
        offset=av-s*mid
    f=[s*k+offset for k in c];r=[k-j for j,k in zip(b,f)]
    ss=sum(q*q for q in r);den=sum(q*q for q in b);span=project_span or max(b)-min(b)
    return dict(x=a,exp=b,theory=f,residual=r,scale=s,offset=offset,nrmse=100*math.sqrt(ss/len(a))/span if span>1e-12 else None,R=ss/den if den>0 else None,window=(lo,hi),plot=(x,[s*k+offset for k in ys]))

def csv_data(fit,params=None,backend='table',width_source='',experiment='',theory='',synthetic=False):
    """Keep the four spectrum columns first. Write the exact scoring context alongside."""
    def label(v):
        value=' '.join(str(v or '').split()).replace(',','，').replace('#','＃').replace('!','！')
        return "'"+value if value.startswith(('=','+','-','@')) else value
    s=io.StringIO();w=csv.writer(s)
    cols=['Energy_eV','Synthetic' if synthetic else 'Experiment','Theory','Theory_minus_Experiment']
    metadata=dict(Backend=backend,Experiment_source=label(experiment),Theory_source=label(theory),
                  Window_min_eV=fit['window'][0],Window_max_eV=fit['window'][1],Points=len(fit['x']),
                  NRMSE_pct=fit['nrmse'],R_factor=fit['R'],Scale=fit['scale'],Offset=fit.get('offset',0),
                  Gamma_hole_source=width_source)
    for k,name in zip(('shift','gh','gm','gs','cut','ec','el'),
                      ('Delta_E','Gamma_hole','Gamma_max','Gaussian_FWHM','E_cut','Ecent','Elarg')):
        metadata[name+'_eV']=(params or {}).get(k)
    w.writerow([*cols,*metadata])
    for row in zip(fit['x'],fit['exp'],fit['theory'],fit['residual']):
        w.writerow([*row,*metadata.values()])
    return s.getvalue()


# Scaled plot primitives; both desktop backends render from the same data.
def plot(draw,w,h,traces,window=None,residual=False,highlight=None):
    if w<100 or h<100:return
    draw.rect(0,0,w,h,'#ffffff')
    if not traces:
        draw.text(w/2,h/2-12,'导入实验谱和结构，选择吸收原子','#526277','center')
        draw.text(w/2,h/2+15,'已有计算结果也可直接导入理论谱','#8090a1','center')
        return
    left=76;right=w-44;top=42;bottom=h-60
    x0,x1=window or (min(x[0] for x,y,c,n in traces),max(x[-1] for x,y,c,n in traces))
    data=[v for x,y,c,n in traces for e,v in zip(x,y) if x0<=e<=x1]
    if not data or x1<=x0:return
    y0,y1=min(data),max(data)
    if residual:
        limit=max(abs(y0),abs(y1),1e-12);y0,y1=-limit,limit
    if y1<=y0:y1=y0+1
    margin=(y1-y0)*.08;y0-=margin;y1+=margin
    sx=lambda x:left+(x-x0)/(x1-x0)*(right-left)
    sy=lambda y:bottom-(y-y0)/(y1-y0)*(bottom-top)
    if highlight:
        a,b=highlight
        draw.rect(sx(a),top,sx(b)-sx(a),bottom-top,'#e7f6f2')
    if residual:draw.line([(left,sy(0)),(right,sy(0))],'#81909f',1)
    for i in range(6):
        a=left+(right-left)*i/5;t=bottom-(bottom-top)*i/5
        draw.line([(a,top),(a,bottom)],'#e9edf2',1)
        draw.line([(left,t),(right,t)],'#e9edf2',1)
        draw.text(a,bottom+18,format(x0+(x1-x0)*i/5,'.1f'),'#425365','center')
        draw.text(left-8,t,format(y0+(y1-y0)*i/5,'.3g'),'#425365','right')
    draw.line([(left,top),(left,bottom),(right,bottom)],'#526277',1)
    draw.text((left+right)/2,h-13,'Energy (eV)','#334155','center')
    draw.text(9,12,'Δμ' if residual else 'μ(E)','#334155','left')
    for k,(x,y,color,name) in enumerate(traces):
        ids=[i for i,v in enumerate(x) if x0<=v<=x1]
        pts=[(sx(x[i]),sy(y[i])) for i in ids]
        if len(pts)>1:draw.line(pts,color,2)
        if len(pts)==1:draw.line([(pts[0][0]-1,pts[0][1]),(pts[0][0]+1,pts[0][1])],color,2)
        a=left+110*k;draw.line([(a,21),(a+22,21)],color,3);draw.text(a+29,21,name,'#334155','left')
