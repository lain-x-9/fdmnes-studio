"""Local Pd K dual-window scoring. One unbroadened native spectrum per structure."""
from bisect import bisect_right
import csv
import math
from itertools import product

from engine import LIMITS, conv_input, save, txt
from model import defaults, interpolation, points_digest
from pd_profile import (BOUNDS, EXTENDED, FWHM, HEIGHT, PEAK, SHORT, SHOULDER, SPAN,
                        digest, positive_affine)
from quickconv import Kernel, preview_text
from structures import check


def peak(x,y,span):
    """Highest local maximum by two-sided prominence, including flat tops."""
    best=None
    for i in range(1,len(y)-1):
        if y[i]<=y[i-1]:continue
        j=i
        while j+1<len(y) and y[j+1]==y[i]:j+=1
        mid=(i+j)//2
        if j+1==len(y) or y[j+1]>=y[i] or not PEAK[0]<=x[mid]<=PEAK[1]:continue
        left=right=y[i]
        for k in range(i-1,-1,-1):
            if y[k]>y[i]:break
            left=min(left,y[k])
        for k in range(j+1,len(y)):
            if y[k]>y[i]:break
            right=min(right,y[k])
        if y[i]-max(left,right)>=.001*span and (best is None or y[mid]>y[best]):best=mid
    return None if best is None else x[best]


def classify(error,delta,height):
    reasons=[]
    if error>=3:reasons.append('长窗误差 ≥ 3%')
    if delta is None:reasons.append('缺少可识别主峰')
    elif abs(delta)>3:reasons.append('主峰偏差 > 3 eV')
    if height<=0:reasons.append('两点高差 ≤ 0')
    return reasons


def metric_row(x,y,pred,span,experiment_peak):
    """All features come from the same scaled prediction on the observed grid."""
    theory_peak=peak(x,pred,span)
    delta=None if theory_peak is None or experiment_peak is None else theory_peak-experiment_peak
    high,low=[interpolation(x,pred,e) for e in HEIGHT]
    residual=[u-v for u,v in zip(pred,y)]
    ss=sum(t*t for t in residual)
    def region(bounds):
        part=[t for e,t in zip(x,residual) if bounds[0]<=e<=bounds[1]]
        return 100*math.sqrt(sum(t*t for t in part)/len(part))/span if part else None
    error=100*math.sqrt(ss/len(y))/span
    tail=[i for i,t in enumerate(x) if t>PEAK[1]]
    valley=min(tail,key=pred.__getitem__) if tail else None
    crest=max(tail,key=pred.__getitem__) if tail else None
    return dict(nrmse=error,R=ss/sum(v*v for v in y),peak_diff_eV=delta,
                exp_peak_eV=experiment_peak,fit_peak_eV=theory_peak,delta_mu=high-low,
                shoulder_pct=region(SHOULDER),post_pct=region((PEAK[1],EXTENDED[1])),
                post_min_eV=x[valley] if tail else None,post_max_eV=x[crest] if tail else None,
                post_min_mu=pred[valley] if tail else None,post_max_mu=pred[crest] if tail else None)


def select(rows):
    check(rows,'没有正比例的可用候选，请检查实验谱和原谱')
    return min(rows,key=lambda r:r['nrmse']),min((r for r in rows if r['passed']),key=lambda r:r['nrmse'],default=None)


def covered(grid,window,shifts):
    return grid[0]+shifts[1]<=window[0]+1e-8 and grid[-1]+shifts[0]>=window[1]-1e-8


def optimize_window(job,kernel,x,y,span,base,gate):
    """Refine both the numerical minimum and the best qualifying solution."""
    grid=[v+kernel.meta[0] for v in kernel.grid]
    exp_peak=peak(x,y,span)
    mappings={};rows=[];seen=set()
    def evaluate(p):
        job.alive()
        key=tuple(p[k] for k in LIMITS)
        if key in seen:return
        seen.add(key)
        s=p['shift']
        if s not in mappings:
            mapping=[]
            for e in x:
                a=e-s
                i=max(0,min(len(grid)-2,bisect_right(grid,a)-1))
                mapping.append((i,(a-grid[i])/(grid[i+1]-grid[i])))
            if len(mappings)>=64:mappings.pop(next(iter(mappings)))
            mappings[s]=mapping
        z=kernel.curve(p)
        vals=[z[i]+t*(z[i+1]-z[i]) for i,t in mappings[s]]
        fit=positive_affine(y,vals)
        if fit is None:return
        scale,offset=fit
        pred=[scale*v+offset for v in vals]
        row=metric_row(x,y,pred,span,exp_peak)
        failures=classify(row['nrmse'],row['peak_diff_eV'],row['delta_mu']) if gate else []
        near=[k for k,(a,b) in BOUNDS.items() if min(p[k]-a,b-p[k])<=.01*(b-a)]
        # Also retain the original multiplicative, within-window diagnostic.
        m=max(0.,sum(a*b for a,b in zip(vals,y))/max(1e-300,sum(a*a for a in vals)))
        legacy=100*math.sqrt(sum((m*a-b)**2 for a,b in zip(vals,y))/len(y))/(max(y)-min(y))
        row.update(**p,scale=scale,offset=offset,extra_sigma_eV=p['gs']/FWHM,
                   studio_window_pct=legacy,boundary=near,passed=not failures if gate else None,
                   reasons=failures)
        rows.append(row)
        return row
    baseline=evaluate(base)
    for rnd in range(3):
        centers=[base] if rnd==0 else [r for r in select(rows) if r]
        for center in centers:
            def axis(k,n):
                a,b=BOUNDS[k];width=(b-a)/4**rnd
                lo=max(a,center[k]-width);hi=min(b,center[k]+width)
                return sorted({center[k],*[lo+(hi-lo)*i/n for i in range(n+1)]})
            for gs,shift in product(axis('gs',12),axis('shift',20)):
                evaluate(dict(base,gs=gs,shift=shift))
    lowest,selected=select(rows)
    return dict(baseline=baseline,lowest=lowest,selected=selected),rows


def curves(kernel,x,row):
    grid=[v+kernel.meta[0]+row['shift'] for v in kernel.grid]
    z=kernel.curve(row)
    return [row['scale']*interpolation(grid,z,e)+row['offset'] for e in x]


def export_window(folder,label,kernel,x,y,solutions,rows):
    predictions={name:curves(kernel,x,r) for name,r in solutions.items() if r}
    with (folder/(label+'_curves.csv')).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['Energy_eV','Experiment']+[k for key in predictions for k in (key,key+'_minus_experiment')])
        for i,(e,v) in enumerate(zip(x,y)):
            w.writerow([e,v]+[a for z in predictions.values() for a in (z[i],z[i]-v)])
    with (folder/(label+'_ranking.csv')).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(sorted(rows,key=lambda r:r['nrmse']))
    # A static vector plot is usable offline, including on the bundled runtime.
    chart=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 490" width="900" height="490">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<g font-family="sans-serif" font-size="14" fill="#234">']
    colors={'experiment':'#163b70','baseline':'#88939d','lowest':'#e68627','selected':'#008475'}
    for panel,(top,height) in enumerate(((51,244),(329,102))):
        lines={k:[a-b for a,b in zip(z,y)] for k,z in predictions.items()} if panel else dict(experiment=y,**predictions)
        lo=min(map(min,lines.values()));hi=max(map(max,lines.values()))
        if panel:hi=max(abs(lo),abs(hi),1e-8);lo=-hi
        def sx(v):return 85+780*(v-x[0])/(x[-1]-x[0])
        def sy(v):return top+height*(hi-v)/max(hi-lo,1e-12)
        for i in range(3):
            v=lo+(hi-lo)*i/2
            chart.append(f'<path d="M85 {sy(v)}h780" stroke="#dae1e8"/><text x="74" y="{sy(v)+5}" text-anchor="end">{v:.3g}</text>')
        for k,z in lines.items():
            pts=' '.join(f'{sx(e):.2f},{sy(v):.2f}' for e,v in zip(x,z))
            chart.append(f'<polyline points="{pts}" stroke="{colors[k]}" fill="none" stroke-width="2"/>')
            if not panel:chart.append(f'<text x="{300+list(colors).index(k)*138}" y="26" fill="{colors[k]}">{k}</text>')
    for i in range(6):
        e=x[0]+(x[-1]-x[0])*i/5
        chart.append(f'<text x="{sx(e)}" y="454" text-anchor="middle">{e:.1f}</text>')
    chart+= [f'<text x="18" y="26">{label} · μ(E)</text><text x="18" y="318">fit − experiment</text>',
             '<text x="436" y="481">Energy (eV)</text></g></svg>']
    txt(folder/(label+'.svg'),'\n'.join(chart))


def run_dual(job,raw,a,source):
    wd=job.folder;kernel=Kernel(raw)
    check(kernel.meta[1:4]==[46.,1.,1.] and abs(kernel.meta[0]-24350)<10,'仅支持 Pd K 边未卷积原谱')
    meta=a.meta or {}
    check(meta.get('verified'),'请先核验实验表与项目配置')
    gate=bool(meta.get('verified') and not meta.get('reference'))
    info=dict(kind='xanes',method='studio-local-dual-window',element='Pd',edge='K',native_calls=0,
              profile=meta.get('profile'),sample=meta.get('sample'),column=meta.get('column'),
              experiment_sha256=meta.get('experiment_sha256'),raw_sha256=digest(raw.encode('ascii')),
              **source,short_eV=SHORT,extended_eV=EXTENDED,span_eV=SPAN,eligible=gate,
              baseline=None,lowest=None,selected=None,evaluated=0)
    p=dict(defaults(raw,6.24),gm=15.)
    check(p['cut']==kernel.meta[6],'原谱 E_cut 超出支持范围')
    req=dict(params=p,bounds=BOUNDS,window=EXTENDED,rounds=3,
             exp=dict(x=a.x,y=a.y,name=a.name,meta=meta),method=info['method'])
    save(wd/'request.json',req);txt(wd/'raw.txt',raw)
    required=[EXTENDED[0]-10-kernel.meta[0],EXTENDED[1]+10-kernel.meta[0]]
    if (not covered(kernel.grid,[v-kernel.meta[0] for v in EXTENDED],BOUNDS['shift'])
            or a.x[0]>SPAN[0]+1e-8 or a.x[-1]<SPAN[1]-1e-8):
        info.update(status='insufficient_window',required_raw_relative_eV=required,
                    reason='原谱需覆盖整个平移范围，实验谱需覆盖归一极差窗口')
        save(wd/'xanes.json',info)
        raise ValueError(f'能窗覆盖不足。原谱需覆盖 {required[0]:.1f} 至 {required[1]:.1f} eV，建议 −30 至 120 eV。实验需覆盖 24340.2–24460.2 eV')
    info['raw_relative_eV']=[kernel.grid[0],kernel.grid[-1]]
    info['margin_eV']=min(required[0]-kernel.grid[0],kernel.grid[-1]-required[1])
    info['margin_warning']=info['margin_eV']<3*BOUNDS['gs'][1]/FWHM
    vals=[t for e,t in zip(a.x,a.y) if SPAN[0]<=e<=SPAN[1]]
    check(len(vals)>=12 and max(vals)-min(vals)>1e-9,'归一极差不足')
    span=max(vals)-min(vals);info['span']=span
    for label,window in [('short',SHORT),('extended',EXTENDED)]:
        cells=[(e,t) for e,t in zip(a.x,a.y) if window[0]<=e<=window[1]]
        check(len(cells)>=12,'双窗实验点不足')
        x,y=zip(*cells)
        check(x[0]<=PEAK[0] and x[-1]>=PEAK[1] and max(y)-min(y)>1e-9
              and any(SHOULDER[0]<=e<=SHOULDER[1] for e in x),'肩峰或主峰区无数据')
        sol,rows=optimize_window(job,kernel,x,y,span,p,gate and label=='extended')
        job.alive()
        for r in rows:
            r[label+'_pct']=r['nrmse']
            r['shift_eV']=r['shift']
        for key,r in sol.items():
            if r:sol[key]=dict(r,source=label+'_curves.csv#'+key)
        export_window(wd,label,kernel,x,y,sol,rows)
        info[label]=dict(**sol,evaluated=len(rows))
        if label=='short':continue
        info.update(**sol,evaluated=len(rows))
    chosen=sol['selected'] or sol['lowest']
    info['status']=('passed' if sol['selected'] else 'no_pass') if gate else 'diagnostic'
    info['display']='selected' if sol['selected'] else 'lowest'
    info['short_refit_pct']=info['short']['lowest']['nrmse']
    info['short_fixed_pct']=100*math.sqrt(sum((u-v)**2 for e,u,v in zip(x,curves(kernel,x,chosen),y)
        if e<=SHORT[1])/sum(e<=SHORT[1] for e in x))/span
    from model import compare,Spectrum
    edge=kernel.meta[0];e0=meta['e0']
    sim=Spectrum('raw',[v+edge for v in kernel.grid],kernel.y)
    legacy_window=[max(a.x[0],e0-15,sim.x[0]+10),min(a.x[-1],e0+50,sim.x[-1]-10)]
    legacy=compare(a,sim,kernel.curve(chosen),chosen,legacy_window)
    info.update(studio_fixed_window_eV=legacy_window,studio_fixed_pct=legacy['nrmse'] if legacy else None)
    save(wd/'xanes.json',info)
    # Keep Studio's normal file contract while separating lowest and qualifying.
    base=sol['baseline'] or sol['lowest']
    params={k:chosen[k] for k in LIMITS}
    yy=kernel.curve(params);initial=kernel.curve(base)
    inp=conv_input(params);preview=preview_text(kernel.grid,yy)
    txt(wd/'conv.txt',inp);txt(wd/'preview_local.txt',preview);txt(wd/'fdmfile.txt','1\nconv.txt\n')
    txt(wd/'ranking.csv',(wd/'extended_ranking.csv').read_text(encoding='utf8'))
    save(wd/'settings.json',dict(params=dict(params,auto=True),backend='local',native_calls=0,
        comparisonWindow=EXTENDED,scale=chosen['scale'],offset=chosen['offset'],projectSpan=span,
        experiment=a.name,pointsDigest=points_digest(a),display=info['display'],status=info['status']))
    with (wd/'comparison_local.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['Energy_eV','Experiment','Theory','Theory_minus_Experiment'])
        w.writerows((e,t,v,v-t) for e,t,v in zip(x,y,curves(kernel,x,chosen)))
    return dict(best=chosen,initial=base,params=params,window=EXTENDED,local=yy,initialLocal=initial,
                input=inp,output=preview,initialInput=conv_input(base),initialOutput=preview_text(kernel.grid,initial),
                count=len(rows),calls=0,backend='local',points=len(x),boundary=chosen['boundary'],
                near_boundary=[],pd=info)
