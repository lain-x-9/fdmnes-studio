"""Opt-in Pd K research profile. Never run code from imported bundles."""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import zipfile

from structures import check
from model import Spectrum

MAIN={'weight':3,'k':[3,10],'R':[1.2,3],'S02':.822}
SHORT=(24340.2,24398.2)
EXTENDED=(24340.2,24440.2)
SPAN=(24340.2,24460.2)
SHOULDER=(24357.2,24368.2)
PEAK=(24355,24392)
HEIGHT=(24378.2,24364.2)
FWHM=math.sqrt(8*math.log(2))
BOUNDS={'shift':[-10.,10.],'gs':[0.,3*FWHM]}
GRID='-30 0.5 60 1 120'


def digest(data):
    return sha256(data).hexdigest()


def validated_identity(cfg):
    check(isinstance(cfg,dict) and isinstance(cfg.get('profile'),str) and 0<len(cfg['profile'])<=128
          and isinstance(cfg.get('sha256'),str) and re.fullmatch('[0-9a-f]{64}',cfg['sha256']),
          '缺少项目标识或实验文件校验值')
    return dict(profile=cfg['profile'],sha256=cfg['sha256'])


def read_profile(path):
    """Only read three small JSON assets and require the implemented protocol."""
    check(Path(path).stat().st_size<=16000000,'项目配置包过大')
    with zipfile.ZipFile(path) as z:
        def asset(name):
            suffix=name+'/assets/pd-k.json'
            matches=[p for p in z.infolist() if p.filename==suffix or p.filename.endswith('/'+suffix)]
            check(len(matches)==1 and matches[0].file_size<65536,'缺少唯一的 '+suffix)
            return json.loads(z.read(matches[0]).decode('utf-8-sig'))
        x,e,j=map(asset,('xanes-fit','exafs-fit','xas-joint-validation'))
    ident=validated_identity(x)
    check(ident==validated_identity(e)==validated_identity(j),'三份配置对应的实验文件或项目不同')
    columns=x['columns'];samples=e['columns']
    check(isinstance(columns,dict) and isinstance(samples,dict) and samples and samples==j['columns']
          and all(k.strip() and len(k)<=64 and type(v) is int and 2<=v<=512 for k,v in columns.items())
          and len(set(columns.values()))==len(columns)
          and all(type(v) is int and columns.get(k)==v for k,v in samples.items()),'样品列不唯一或项目列号不一致')
    ident.update(columns=columns,samples=samples)
    for key,window in [('short',SHORT),('extended',EXTENDED),('span',SPAN),('shoulder',SHOULDER),('peak',PEAK),('height',HEIGHT)]:
        check(x[key+'_eV']==list(window),'不支持的窗口 '+key)
    for key,value in [('nrmse_pct_lt',3),('peak_abs_eV_le',3),('delta_mu_gt',0)]:
        check(x[key]==j[key]==value,'近边阈值不匹配')
    check(j['structure_R_pct_lt']==2 and j['main_settings']==MAIN,'扩展边主窗不匹配')
    check(all(e[k]==v for k,v in dict(S02=.822,de_eV=[-10,10],k_Ainv=[3,10],R_A=[1.2,3],
          weight=3,window='hanning',dk=1,Rbkg_A=1).items()),'扩展边参数不匹配')
    expected=dict(radius_A=6,R_self_A=6,solver='Green',scf=False,shift_eV=[-10,10],
                  extra_sigma_eV=[0,3],Gamma_hole=6.24,Gamma_max=15,Ecent=30,Elarg=30)
    check(all(x['project'].get(k)==v for k,v in expected.items()),'此版本不支持不同的项目参数')
    return ident


def project_targets(item,profile):
    """Only the original bytes qualify. Do not shift or renormalize these columns."""
    check(item.get('sha256')==profile['sha256'],'实验文件校验不符，不能按项目列号读取')
    rows=item['rows']
    from automatic import edge_position
    cols=[1,*profile['columns'].values()]
    check(all(len(row)>=max(cols) and all(row[i-1] is not None for i in cols) for row in rows),'规范实验表缺列或缺值')
    x=[row[0] for row in rows]
    check(all(a<b for a,b in zip(x,x[1:])),'能量数据需要严格递增')
    out=[]
    for key,col in profile['columns'].items():
        e0=edge_position(x,[r[col-1] for r in rows])
        meta=dict(label=key,sample=key,profile=profile['profile'],column=col,experiment_sha256=profile['sha256'],
                  energy_column=1,intensity_column=col,energy_unit='eV',normalization='supplied',
                  e0=e0,derivative_e0=e0,shift=0,reference=key not in profile["samples"],verified=True,detail=f'已核验 · 第 {col} 列 · 保留归一化值')
        out.append(Spectrum(item['name']+' · '+key,x,[r[col-1] for r in rows],meta=meta))
    return out,[]


def matched_targets(item,path,profile):
    if item['sha256']==profile['sha256']:return project_targets(item,profile)[0]
    from model import load
    check(len(item['header'])==2 and [h.lower() for h in item['header']]==['energy_ev','norm'],
          '请导入项目原表或 Energy_eV,norm 两列文件。其他实验请先退出项目模式。')
    original=Path(path).with_name('E.txt')
    check(original.is_file(),'请将可核验的 E.txt 放在两列谱旁，或退出项目模式')
    full=project_targets(load(original,'exp'),profile)[0]
    matches=[a for a in full if len(a.x)==len(item['rows']) and
             all(len(row)==2 and all(t is not None for t in row)
                 and abs(row[0]-x)<=1e-8 and abs(row[1]-y)<=1e-8
                 for row,x,y in zip(item['rows'],a.x,a.y))]
    check(len(matches)==1,'无法唯一对应实验原表，请直接导入已核验的原表并选列')
    return matches


def positive_affine(y,z):
    """Least squares y ≈ scale*z + offset, rejecting degenerate spectra."""
    av=sum(y)/len(y);mid=sum(z)/len(z)
    den=sum((v-mid)**2 for v in z)
    if den<=1e-30:return None
    scale=sum((t-av)*(v-mid) for t,v in zip(y,z))/den
    if not 0<scale<math.inf:return None
    return scale,av-scale*mid


def joint(x,e,profile):
    """Pair one XANES result with a separately produced FEFF/Larch record."""
    def metric(v):
        check(type(v) in (int,float) and math.isfinite(v),'缺少有限指标')
        return v
    def pct(v):
        check(metric(v)>=0,'误差不能为负')
        return v
    def valid_sha(v):
        return isinstance(v,str) and bool(re.fullmatch('[0-9a-f]{64}',v))
    check(isinstance(x,dict) and isinstance(e,dict),'需要两份结果对象')
    check(x.get('kind')=='xanes' and e.get('kind')=='exafs','请选择 xanes.json 和 exafs.json')
    sample=x.get('sample')
    check(profile and sample in profile['samples'] and x.get('column')==profile['samples'][sample] and
          x.get('profile')==profile['profile'] and x.get('experiment_sha256')==profile['sha256'],
          '未核验项目、样品或实验列，请导入对应配置')
    for key in ('profile','experiment_sha256','sample','column'):
        check(x.get(key)==e.get(key),'无法配对，来源不同 '+key)

    result=dict(element='Pd',edge='K',xanes_method=x.get('method'),sample=sample,column=x['column'],profile=x['profile'],experiment_sha256=x['experiment_sha256'],
                sites=x.get('sites'),structure_sha256=x.get('structure_sha256'),joint_screen=None,
                xanes_pass=None,structure_pass=None,structure_R_pct=None,shell_R_pct={},review=[])
    def stop(reason):
        return dict(result,decision=reason)
    for key in ('structure_sha256','sites','frame','element','edge','weights','absorber_count'):
        if x.get(key) is not None and e.get(key) is not None:
            check(x[key]==e[key],'无法配对，来源不同 '+key)
    for item in (x,e):
        if not item.get('element') or not item.get('edge'):return stop('缺少吸收元素或边')
        check(item['element']=='Pd' and item['edge']=='K','仅支持 Pd K 边')
    if not e.get('main_settings'):return stop('缺少扩展边回评条件')
    check(e['main_settings']==MAIN,'扩展边主窗、权重或 S₀² 不匹配')
    for key in ('frame','weights'):
        if (x.get(key) is None)!=(e.get(key) is None):return stop('配对信息不完整 '+key)
    if x.get('status')=='insufficient_window':
        result['required_raw_relative_eV']=x.get('required_raw_relative_eV')
        return stop('近边能窗覆盖不足，未作联合判读')
    check(x.get('method') in ('studio-local-fixed-window','project-profile','studio-local-dual-window'),'未知近边评分方法')
    if x.get('status') not in (None,'done','ok','passed','no_pass','completed','success'):
        return stop('近边任务未完成或仅供诊断')
    if 'selected' not in x:return stop('缺少选解记录')
    row=x.get('selected') or x.get('lowest')
    if row is None:return stop('缺少可评估的近边曲线')
    if row.get('extended_pct') is None or 'peak_diff_eV' not in row or row.get('delta_mu') is None:
        return stop('近边指标缺失，无法联合判读')
    peak=row['peak_diff_eV']
    ok=pct(row['extended_pct'])<3 and peak is not None and abs(metric(peak))<=3 and metric(row['delta_mu'])>0
    check(ok==(x.get('selected') is not None) and x.get('status')!=('no_pass' if ok else 'passed'),
          '候选标记和峰形条件不一致')
    result.update(xanes_pass=ok,extended_pct=row['extended_pct'],peak_diff_eV=peak,delta_mu=row['delta_mu'])
    issues=result['review']
    if row.get('boundary'):issues.append('近边参数触界或接近边界')
    if x['method'].startswith('studio-local'):issues.append('本地近边候选待原生复核')
    if ok and not (x.get('baseline') or {}).get('passed'):issues.append('需复核共享基线与单独调参的差异')
    if e.get('status','done') not in ('done','ok','success','completed'):
        return stop('外部任务未完成，结构路径未判定')
    for name,r in e.get('shells',{}).items():
        if r.get('main_pct') is not None:result['shell_R_pct'][name]=pct(r['main_pct'])
    s=e.get('structure')
    if s is None:return stop('无完整结构路径，未作结构判定')
    for item in (x,e):
        if not valid_sha(item.get('structure_sha256')) or not item.get('sites'):
            return stop('缺少可核验的结构或位点，未配对')
        sites=item['sites']
        check(isinstance(sites,list) and len(sites)==1 and type(sites[0]) is int and sites[0]>0
              and item.get('absorber_count',1)==1,'仅支持同一单 Pd 位点')
    if s.get('skipped') or s.get('status','done') not in ('done','ok','success','completed'):
        return stop('外部任务未完成，结构路径未判定')
    if any(s.get(k) is None for k in ('nvar','nind','rank','converged','main_pct')):
        return stop('结构诊断缺失，未判定')
    nv=metric(s['nvar']);ni=metric(s['nind'])
    if type(s['nvar']) is not int or type(s['rank']) is not int:return stop('变量数与秩需为整数')
    converged=s['converged']
    if type(converged) is not bool:converged=metric(converged)>=1
    if not converged or not 0<nv<ni or metric(s['rank'])!=nv:
        return stop('结构拟合未收敛、秩不足或独立点数不足')
    val=pct(s['main_pct']);ep=val<2
    result.update(structure_R_pct=val,structure_pass=ep,joint_screen=ok and ep)
    if s.get('boundary'):issues.append('路径参数触界')
    if s.get('correlation') and abs(metric(s['correlation'][2]))>=.95:issues.append('结构参数高相关')
    if metric(s.get('repeat',0))<2:issues.append('最优解缺少多起点重复')
    if ni-nv<1.5:issues.append('变量数接近独立点数')
    if e.get('fit_settings')!=dict(weight=3,kmax=10,rmin=1.2):issues.append('变窗或变权重后回评')
    if s.get('k2_pct') is not None and (pct(s['k2_pct'])<2)!=ep:issues.append('k² 对照与 k³ 主窗结论不同')
    return stop({(True,True):'两项数值初筛通过，仍需复核稳定性和竞争结构',
                 (True,False):'仅近边通过，复查简并度、相移和局部几何',
                 (False,True):'仅结构路径通过，复查能量轴、位点和峰后形状',
                 (False,False):'两项均未通过，先查参考谱和处理流程'}[ok,ep])
