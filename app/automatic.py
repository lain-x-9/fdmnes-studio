"""Automatic XANES import, one structure calculation and independent local fits."""
import csv
import math
import re
from bisect import bisect_left, bisect_right
from statistics import median

from edges import EDGES
from engine import Job, LIMITS, output, save
from model import Spectrum, defaults, from_group, from_table
from structures import check, render, DEFAULT_RADIUS


def edge_position(x, y):
    """Locate a sustained positive step. A single sharp spike is not an edge."""
    check(len(x)>=12 and x[-1]-x[0]>=16, '能区过短，无法可靠识别吸收边')
    smooth=[y[0]]+[median(y[i-1:i+2]) for i in range(1,len(y)-1)]+[y[-1]]
    scores=[]
    for i in range(2,len(x)-2):
        a,b=x[i]-2,x[i]+2
        l=max(0,bisect_right(x,a)-1);r=min(len(x)-1,bisect_left(x,b))
        if x[i]-x[0]<4 or x[-1]-x[i]<8:continue
        scores.append(((smooth[r]-smooth[l])/(x[r]-x[l]),i))
    check(scores,'有效能量点不足')
    slope,i=max(scores)
    e=x[i]
    pre=smooth[bisect_left(x,e-35):bisect_left(x,e-3)]
    post=smooth[bisect_right(x,e+4):bisect_right(x,e+40)]
    check(slope>0 and len(pre)>=2 and len(post)>=2,'吸收边前后缺少有效数据')
    ordered=sorted(smooth)
    span=ordered[-1-len(x)//50]-ordered[len(x)//50]
    jump=median(post)-median(pre)
    check(span>1e-12 and jump>.14*span and slope*10>.15*span,
          '没有识别到清晰的正向吸收边，请检查强度列或能量坐标')
    return e


def baseline(points,e0):
    x,y=zip(*points)
    a=sum(x)/len(x);b=sum(y)/len(y)
    slope=sum((u-a)*(v-b) for u,v in points)/sum((u-a)**2 for u in x)
    return b+slope*(e0-a),slope


def prepare(a,normalized=False):
    """Preserve explicit norm, otherwise use a simple linear pre/post-edge step."""
    meta=dict(a.meta or {})
    found=edge_position(a.x,a.y)
    prior=meta.get('e0')
    e0=prior if prior and abs(found-prior)<=8 else found
    meta.update(e0=e0,derivative_e0=found)
    y=a.y
    # Many exported two-column spectra have no header. Avoid subtracting
    # a second baseline when the data already have a near-zero pre-edge
    # and a unit post-edge plateau.
    early=[v for x,v in zip(a.x,y) if -140<=x-e0<=-35]
    late=[v for x,v in zip(a.x,y) if 55<=x-e0<=140]
    if not normalized and len(early)>=4 and len(late)>=4 and abs(median(early))<.06 and .8<median(late)<1.2:
        normalized=True;meta['normalization']='appears normalized'
    if not normalized:
        pre=[(x,v) for x,v in zip(a.x,y) if -150<=x-e0<=-20]
        post=[(x,v) for x,v in zip(a.x,y) if 40<=x-e0<=180]
        if len(pre)>=5 and len(post)>=5 and pre[-1][0]-pre[0][0]>=15 and post[-1][0]-post[0][0]>=15:
            off,slope=baseline(pre,e0)
            jump=baseline(post,e0)[0]-off
            check(jump>1e-12,'估计边跃无效，请检查实验谱')
            y=[(v-off-slope*(x-e0))/jump for x,v in zip(a.x,y)]
            meta.update(normalization='linear',pre=[pre[0][0],pre[-1][0]],
                        post=[post[0][0],post[-1][0]],intercept=off,slope=slope,step=jump)
        else:
            before=[v for x,v in zip(a.x,y) if x<=e0-5]
            after=[v for x,v in zip(a.x,y) if x>=e0+8]
            check(before and after and abs(median(before))<.2*abs(median(after)),
                  '原始谱缺少边前或边后基线，请提供归一化谱或更宽能区')
            meta['normalization']='as supplied (short range)'
    else:meta.setdefault('normalization','supplied')
    return Spectrum(a.name,a.x,y,meta=meta)


def read_experiments(item):
    """Return usable targets and explicit reasons for excluded groups."""
    targets=[];excluded=[]
    if 'groups' in item:
        if item['skipped']:excluded.append(f"工程中有 {item['skipped']} 条记录无法解析")
        for n,g in enumerate(item['groups']):
            try:
                a=from_group(item,n,1,g['y'])
                targets.append(prepare(a,g['y']==3 or '标记为已归一化' in g['detail']))
            except ValueError as e:excluded.append(g['label']+' · '+str(e))
        check(targets,excluded[0] if excluded else '工程没有可用实验谱')
        return targets,excluded

    header=[re.sub(r'[\s_()\[\]<>.-]+','',s.casefold()) for s in item['header']]
    names=lambda pattern:[i for i,s in enumerate(header) if re.fullmatch(pattern,s)]
    # A calibrated energy column is preferred to duplicated unshifted energy.
    energy=names(r'ecal(ev)?|energycal(ev)?|calibratedenergy(ev)?|校准能量(ev)?') or names(r'(e|energy|能量)(kev|ev)?')
    check(len(energy)<=1,'检测到多个能量列')
    i=energy[0] if energy else item['i']
    xs=[r[i] for r in item['rows'] if len(r)>i and r[i] is not None]
    check(xs and min(xs)>0,'相对能量需要明确的 E_edge')
    unit=item['axis'] if i==item['i'] else ''
    if 'kev' in header[i]:unit='keV'
    elif 'ev' in header[i]:unit='eV'
    if not unit:
        if min(xs)>100:unit='eV'
        elif 0.1<=min(xs)<100 and max(xs)-min(xs)<6:unit='keV'
    check(unit in ('eV','keV'),'无法判定能量单位')
    norm=names(r'norm(alized)?(mu|μ)?e?|normalizedabsorption|归一化(吸收)?|experiment|synthetic')
    signal=norm or names(r'(x?mu|μ)e?|abs(orption)?|ln(i0/it)|吸收(系数)?') or names(r'flat(tened)?')
    i0=names('i0');it=names('it|itrans')
    check(len(signal)<=1,'检测到多个实验强度列')
    if not signal and len(i0)==len(it)==1:
        rows=[]
        for row in item['rows']:
            check(len(row)>max(i,i0[0],it[0]) and all(row[j] is not None and row[j]>0 for j in (i0[0],it[0])),
                  '透射计数包含无效值')
            rows.append([row[i],math.log(row[i0[0]]/row[it[0]])])
        a=from_table(dict(name=item['name'],rows=rows),0,1,unit)
        a.meta.update(signal='ln(I0/It)',energy_column=i+1,i0_column=i0[0]+1,it_column=it[0]+1)
    else:
        check(signal or (len(header)==2 and not names('i0|it|itrans|theory|xanes|chi|k|time|counts|if|iref')),
              '无法唯一识别实验强度列')
        j=signal[0] if signal else 1-i
        a=from_table(item,i,j,unit)
        a.meta['signal']=item['header'][j] or f'第 {j+1} 列'
    supplied=bool(norm or (signal and header[signal[0]].startswith('flat')) or item['name'].lower().endswith('.norm'))
    return [prepare(a,supplied)],[]


def match_edge(symbol,e0):
    # Reject ambiguous or poorly calibrated scans instead of silently shifting data.
    matches=sorted((abs(e0-e),name,e) for name,e in zip(('K','L1','L2','L3'),EDGES.get(symbol,[])))
    if not matches or matches[0][0]>min(20,max(7,e0*.004)):return None
    if len(matches)>1 and matches[1][0]-matches[0][0]<4:return None
    return matches[0][1]


def make_plan(model,site,targets):
    symbol=model['atoms'][site-1][0]
    groups={};excluded=[]
    for idx,a in enumerate(targets):
        edge=match_edge(symbol,a.meta['e0'])
        if edge:groups.setdefault(edge,[]).append(idx)
        else:excluded.append(a.name+' · 吸收边不匹配或不明确')
    check(groups,'边位与所选元素不匹配，请核对元素、单位和能量校准。')
    check(len(groups)==1,'同一元素有多个吸收边，请用手动设置或拆分工程。')
    edge,indices=next(iter(groups.items()))
    options=dict(site=site,edge=edge,method='Green',radius=DEFAULT_RADIUS,grid='-30 0.5 60 1 85')
    project=any((a.meta or {}).get('verified') for a in targets)
    if project:
        from pd_profile import GRID
        check(all(a.meta.get('verified') for a in targets),'请勿混合项目谱和通用谱')
        check(symbol=='Pd' and edge=='K' and sum(s=='Pd' for s,_ in model['atoms'])==1,
              '项目模式仅支持单 Pd 结构和 K 边')
        options.update(radius=6.,r_self=6.,SCF=False,grid=GRID)
    render(model,options)
    return dict(project=project,options=options,symbol=symbol,indices=indices,excluded=excluded)


def fit_request(a,raw,gh):
    grid,_,m=output(raw,True)
    e0=a.meta['e0'];edge=m[0]
    check(abs(edge-e0)<=20,'原谱边位与实验相差超过 20 eV，请核对校准')
    check(gh is not None and .1<=gh<=20,'原生输出未给出可用的 Gamma_hole，请人工核对')
    p=defaults(raw,gh)
    check(p['cut']==m[6],'E_cut 超出搜索支持范围')
    lo=max(a.x[0],e0-15,edge+grid[0]+10)
    hi=min(a.x[-1],e0+50,edge+grid[-1]-10)
    check(lo<=e0-4 and hi>=e0+8 and sum(lo<=e<=hi for e in a.x)>=12,
          '共同近边能区不足，建议检查校准和实验范围')
    return dict(raw=raw,exp=dict(name=a.name,x=a.x,y=a.y,meta=a.meta),params=p,
                bounds=dict(shift=[-10.,10.],gm=[2.,18.],gs=[0.,3.]),rounds=3,window=[lo,hi])


def run_auto(job):
    """Use a single native calculation, with independent cancellable local searches."""
    obj=job.payload
    targets=obj['targets'];plan=obj['plan'];wd=job.folder
    save(wd/'plan.json',dict(options=plan['options'],symbol=plan['symbol'],
                             targets=[a.name for a in targets],excluded=obj['excluded']))
    job.alive()
    result=job.compute()
    job.alive()
    result.update(fits=[],excluded=list(obj['excluded']),width_source='spectrum_bav.txt')
    if result.get('gh') is None and plan['symbol']=='Pd' and plan['options']['edge']=='K':
        result.update(gh=6.24,width_source='Pd K preset')
    if result.get('gh') is None:result['width_source']='unavailable'
    for k,idx in enumerate(plan['indices']):
        job.alive()
        a=targets[idx]
        job.state.update(message=f"本地拟合 {k+1}/{len(plan['indices'])} · {a.name}",n=0,total=0)
        folder=wd/f'fit-{idx+1:03d}'
        try:
            if plan.get('project'):
                source=dict(structure_sha256=obj.get('structure_sha256'),sites=[plan['options']['site']],
                            absorber_count=1,options=plan['options'])
                req=dict(raw=result['raw'],exp=a,pd_source=source)
            else:req=fit_request(a,result['raw'],result['gh'])
            folder.mkdir()
            child=Job(None,folder,'search',req)
            child.abort=job.abort
            solution=child.optimize()
            check(solution['best']['scale']>0,'未得到有效的正强度缩放')
            pd=solution.get('pd',{})
            solution['near_boundary']=[key for key,(low,high) in req.get('bounds',{}).items()
                if key not in solution['boundary'] and min(solution['params'][key]-low,high-solution['params'][key])<.01*(high-low)]
            save(folder/'fit.json',solution)
            result['fits'].append(dict(index=idx,folder=folder.name,params=solution['params'],
                status=pd.get('status','standard'),lowest=(pd.get('lowest') or {}).get('extended_pct'),
                selected=(pd.get('selected') or {}).get('extended_pct'),
                initial=solution['initial']['nrmse'],nrmse=solution['best']['nrmse'],R=solution['best']['R'],
                window=solution['window'],boundary=solution['boundary'],near=solution['near_boundary'],count=solution['count']))
        except ValueError as e:result['excluded'].append(a.name+' · '+str(e))
    job.alive()
    with (wd/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f)
        writer.writerow(['Group','Folder','E0_eV','Energy_min_eV','Energy_max_eV',
                         'Initial_NRMSE_pct','NRMSE_pct','R_factor',*LIMITS,'Boundary','Near_boundary','Status','Lowest_pct','Selected_pct'])
        for row in result['fits']:
            a=targets[row['index']]
            name=a.name
            if name.lstrip().startswith(('=','+','-','@')):name="'"+name
            writer.writerow([name,row['folder'],a.meta['e0'],*row['window'],row['initial'],row['nrmse'],
                             row['R'],*[row['params'][k] for k in LIMITS],' '.join(row['boundary']),' '.join(row['near']),
                             row['status'],row['lowest'],row['selected']])
    if result['excluded']:(wd/'skipped.txt').write_text('\n'.join(result['excluded']),encoding='utf-8')
    return result
