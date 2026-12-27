"""FDMNES Studio 0.6.0 desktop controller (Windows Win32 / Linux Tk)."""
import os,sys,time,threading,traceback,json,math,zipfile,shutil,subprocess,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from model import *
from spectra import decode
from structures import structure,render,neighborhood,DEFAULT_RADIUS
from engine import Job,Stopped,save,conv_input
from quickconv import Kernel
from pd_profile import read_profile,matched_targets,digest,joint
from automatic import read_experiments,make_plan,match_edge,prepare
if os.name=='nt':from winui import Window
else:from tkui import Window

STATE=Path.home()/'.fdmnes-studio'
CONF=STATE/('windows.txt' if os.name=='nt' else 'linux.txt')
WORK=Path.home()/'FDMNES-Studio-runs'

def engine_path(p):
    e=Path(p).expanduser().resolve()
    check(e.is_file() and os.access(e,os.X_OK),'请选择可执行的串行 FDMNES 程序')
    check((e.suffix.lower()=='.exe')==(os.name=='nt'),'请选择当前系统对应的 FDMNES 程序')
    check(not re.search(r'studio|python|parallel|mpi',e.name,re.I),'请选择串行 FDMNES 计算程序')
    return e

def make_folder(kind):
    WORK.mkdir(parents=True,exist_ok=True)
    p=WORK/(time.strftime('%Y%m%d-%H%M%S')+'-'+kind+'-'+secrets.token_hex(3))
    p.mkdir();return p

def show_folder(path):
    if os.name=='nt':os.startfile(str(path))
    else:subprocess.Popen(['xdg-open',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def fields(d,rows,start=16,dy=39,width=500):
    for i,(label,control) in enumerate(rows):
        d.label(label).place(16,start+i*dy,148,31);control.place(170,start+i*dy,width-186,30)

class App:
    def __init__(self,w=None):
        self.w=w or Window('FDMNES Studio',1110,680)
        self.w.onclose=self.close;self.w.ondrop=self.drop
        self.exe=None;self.exp=None;self.sim=None;self.raw_source=None;self.struct=None;self.struct_text=None;self.struct_path=None
        self.profile=None;self.project_span=None;self.struct_sha=None
        self.params=defaults();self.initial=dict(self.params);self.setting=False;self.dirty=False;self.invalid=False
        self.kernel=None;self.job=None;self.thread=None;self.done=None;self.manual_sig=None;self.native=None;self.cache={};self.fit=None;self.best=None;self.fit_window=None;self.last_folder=None;self.pending_at=0;self.failure=None
        self.note='';self.result_note='';self.config={}
        try:self.exe=engine_path(CONF.read_text(encoding='utf8').strip())
        except (OSError,ValueError):pass
        self.targets=[];self.skipped=[];self.batch=None;self.batch_dir=None;self.labels=[]
        self.awaiting_exp=False
        self.controls=[];w=self.w
        self.automatic=w.check('自动拟合',True,self.mode_changed)
        self.b_xas=w.button('Pd K 项目…',self.xas_dialog)
        self.b_structure=w.button('导入结构',self.open_structure)
        self.b_calculate=w.button('吸收原子',self.choose_site)
        self.b_engine=w.button('FDMNES…',self.engine_dialog)
        self.b_exp=w.button('实验谱…',lambda:self.open_spectrum('exp'))
        self.b_sim=w.button('理论谱…',lambda:self.open_spectrum('sim'))
        self.expname=w.combo(['未导入 · .prj / .norm / CSV'],self.switch_target)
        self.simname=w.label('未导入 · 原谱 / _conv.txt / result.txt')
        self.structname=w.label('未导入结构')
        self.b_window=w.button('拟合能区…',self.window_dialog)
        self.b_export=w.button('导出 CSV',self.export)
        self.b_bundle=w.button('保存方案',self.bundle)
        self.b_verify=w.button('原生复核',self.verify)
        self.b_stop=w.button('停止',self.stop)
        self.b_folder=w.button('结果目录',self.open_folder)
        self.plabel=w.label('卷积参数')
        self.pfields={}
        for key,label,lo,hi,step,val in PARAMS:
            name=w.label(label+' (eV)')
            edit=w.entry(val,lambda key=key:self.edited(key))
            bar=w.slider(lo,hi,step,val,lambda key=key:self.slid(key))
            self.pfields[key]=(name,edit,bar)
        self.auto=w.check('自动缩放理论强度',True,self.refresh)
        self.b_reset=w.button('重置',self.reset)
        self.b_search=w.button('搜索卷积',self.search_dialog)
        self.b_best=w.button('采用最优',self.apply_best)
        self.score=w.label('NRMSE —    R-factor —')
        self.status=w.label('');self.substatus=w.label('')
        self.w.onresize=self.layout;self.layout();self.refresh();w.after(70,self.tick)
    def layout(self):
        w,h=self.w.size()
        if w<400 or h<400:w,h=1110,680
        p=306;rx=max(590,w-p-14);pw=w-rx-12;cw=rx-27
        def pos(c,x,y,a,b=30):c.place(x,y,a,b)
        for i,c in enumerate([self.b_structure,self.b_calculate,self.b_engine]):
            pos(c,12+i*112,12,104)
        pos(self.structname,354,12,max(20,rx-368));pos(self.automatic,rx,12,134);pos(self.b_xas,rx+138,12,pw-138)
        pos(self.b_exp,12,52,100);pos(self.expname,120,52,cw-106)
        pos(self.b_sim,12,88,100);pos(self.simname,120,88,cw-106)
        self.chart_box=(12,128,cw,max(245,h-245))
        pos(self.b_window,12,h-108,94);pos(self.b_export,112,h-108,86);pos(self.b_bundle,204,h-108,86);pos(self.b_verify,296,h-108,108);pos(self.b_folder,410,h-108,86);pos(self.b_stop,502,h-108,64)
        pos(self.score,12,h-72,cw,25)
        pos(self.plabel,rx,52,pw,31)
        spacing=min(61,max(49,(h-234)//7));y=91
        for key,_,_,_,_,_ in PARAMS:
            name,edit,bar=self.pfields[key]
            pos(name,rx,y,pw-87,24);pos(edit,rx+pw-82,y,80,25)
            pos(bar,rx,y+25,pw,spacing-28);y+=spacing
        pos(self.auto,rx,y+4,pw,29)
        pos(self.b_reset,rx,y+36,72);pos(self.b_search,rx+78,y+36,pw-78)
        pos(self.b_best,rx,y+71,pw)
        pos(self.status,12,h-44,w-24,22);pos(self.substatus,12,h-22,w-24,20)
        self.redraw()
    def redraw(self):
        if not hasattr(self,'chart_box'):return
        traces=[]
        if self.exp:traces.append((self.exp.x,self.exp.y,'#254d86','实验'))
        current=self.curve()
        self.fit=None
        if self.sim and current is not None and not self.unfitted_group():
            x=[e+self.params['shift'] for e in self.sim.x]
            if self.exp:
                self.fit=compare(self.exp,self.sim,current,self.params,self.fit_window,bool(self.auto.get()),self.project_span)
            if self.fit:x,y=self.fit['plot']
            else:y=current
            traces.append((x,y,'#008475','理论'))
        view=self.fit_window
        if view is None and self.sim:
            x0,x1=self.sim.x[0]+self.params['shift'],self.sim.x[-1]+self.params['shift']
            if self.fit:view=(x0,x1)
            elif self.exp and (x1<self.exp.x[0] or x0>self.exp.x[-1]):view=(self.exp.x[0],self.exp.x[-1])
        self.w.plot(*self.chart_box,lambda d,w,h:plot(d,w,h,traces,view))
        if hasattr(self,'score'):
            f=self.fit
            self.score.set(('项目 · ' if self.project_span else '')+(('NRMSE %.3f%%    R-factor %.6g    × %.5g    %d 点'%(f['nrmse'],f['R'],f['scale'],len(f['x']))) if f and f['nrmse'] is not None and f['R'] is not None else 'NRMSE —    R-factor —'))
    def unfitted_group(self):
        if self.batch is None or not self.targets:return False
        return not any(self.targets[row['index']] is self.exp for row in self.batch['fits'])
    def curve(self):
        if self.sim is None or self.unfitted_group():return None
        if self.sim.raw:
            if self.manual_sig==self.sig() and self.native:return self.native['y']
            return None
        return self.sim.y
    def sig(self):return tuple(self.params[k] for k in LIMITS if k!='shift')
    def refresh(self):
        running=self.job is not None;raw=bool(self.sim and self.sim.raw)
        self.b_search.set('双窗搜索' if self.project_search() else '搜索卷积')
        self.b_xas.enable(not running)
        self.b_xas.set('Pd K · 已启用' if self.profile else 'Pd K 项目…')
        self.automatic.enable(not running)
        self.expname.enable(not running and bool(self.targets))
        self.b_calculate.set('吸收原子' if self.automatic.get() else '计算设置')
        self.simname.set((self.sim.name+('  [原谱]' if raw else '  [已卷积 / 表格]')) if self.sim else '未导入 · 原谱 / _conv.txt / result.txt')
        self.structname.set((self.struct_path.name+' · '+str(len(self.struct['atoms']))+' atoms') if self.struct_path else '未导入结构')
        for c,on in [(self.b_structure,not running),(self.b_calculate,not running and self.struct is not None),(self.b_engine,not running),(self.b_exp,not running),(self.b_sim,not running),(self.b_window,not running and bool(self.exp or self.sim)),(self.b_stop,running),(self.b_folder,self.last_folder is not None),(self.b_reset,not running and bool(self.sim)),(self.b_search,not running and raw and self.exp is not None and self.curve() is not None and not self.invalid),(self.b_best,not running and self.best is not None)]:
            c.enable(on)
        for k,(n,e,s) in self.pfields.items():
            on=not running and self.sim is not None and not self.unfitted_group() and (raw or k=='shift')
            e.enable(on);s.enable(on)
        self.auto.enable(not running)
        self.b_best.set('恢复搜索前' if self.best and all(abs(self.params[k]-self.best['params'][k])<1e-9 for k in LIMITS) and bool(self.auto.get()) else '采用最优')
        if self.best and self.best.get('pd'):
            active=all(self.params[k]==self.best['params'][k] for k in LIMITS) and self.auto.get()
            self.b_best.set(('恢复项目基线' if self.best['pd']['baseline'] else '无有效基线') if active else ('采用合格解' if self.best['pd']['selected'] else '预览最低解（仅诊断）'))
            if active and not self.best['pd']['baseline']:self.b_best.enable(False)
        self.redraw()
        self.b_export.enable(self.fit is not None and not running and not self.invalid)
        self.b_bundle.enable(raw and self.curve() is not None and not running and not self.invalid)
        self.b_verify.enable(raw and self.curve() is not None and not running and not self.invalid)
        if running:
            j=self.job;st=j.state;msg=st.get('message','');n=st.get('n',0);total=st.get('total',0)
            line=msg+(f'  {n}/{total}' if total else '')
        elif self.invalid:line='参数未通过检查，请核对数值范围。'
        elif self.failure:line=self.failure[:250]
        elif self.unfitted_group():line='本组未自动拟合。请查看结果目录中的 skipped.txt。'
        elif raw and self.curve() is None:line='本地卷积计算中…'
        elif self.fit and self.fit_window and self.sim and (self.sim.x[0]+self.params['shift']>self.fit_window[0]+1e-6 or self.sim.x[-1]+self.params['shift']<self.fit_window[1]-1e-6):line='当前理论谱未完全覆盖拟合能区；评分仅使用重叠点。'
        elif self.exp and self.sim and self.fit is None:line='共同能区不足，请检查能量单位、参考点和吸收边。'
        else:line=self.note or ('已卷积结果可平移和评分。调展宽请导入原谱。' if self.sim and not raw else '准备就绪')
        if raw and self.curve() is not None and not running:line=('FDMNES 原生复核 · ' if self.native.get('backend')=='native' else '本地卷积 · ')+line
        if not running and not self.exp and not self.sim and self.automatic.get() and not self.failure:
            line='导入实验谱和结构，然后选择吸收原子。' if not self.struct else '结构已就绪，请导入实验谱。'
        self.status.set(line)
        self.substatus.set(('FDMNES: '+self.exe.name if self.exe else 'FDMNES: 未选择（仅结构计算 / 原生复核需要）')+'    '+self.result_note)
    def set_params(self,params):
        self.setting=True
        try:
            self.params={k:float(params[k]) for k in LIMITS}
            for k,_,lo,hi,step,_ in PARAMS:
                _,e,b=self.pfields[k];e.set(format(self.params[k],'.8g'));b.set(self.params[k])
        finally:self.setting=False
        self.invalid=False;self.mark_dirty()
    def edited(self,key):
        if self.setting:return
        try:
            p={k:float(e.get()) for k,(n,e,b) in self.pfields.items()}
            check(all(math.isfinite(p[k]) and lo<=p[k]<=hi for k,(lo,hi) in LIMITS.items()),'参数超出范围')
            self.params=p;self.invalid=False
            self.setting=True
            try:self.pfields[key][2].set(p[key])
            finally:self.setting=False
            self.mark_dirty()
        except (ValueError,OverflowError):self.invalid=True;self.refresh()
    def slid(self,key):
        if self.setting:return
        self.setting=True
        try:self.pfields[key][1].set(format(float(self.pfields[key][2].get()),'.8g'))
        finally:self.setting=False
        self.edited(key)
    def mark_dirty(self):
        if self.project_span:self.result_note=''
        self.note='';self.failure=None;self.pending_at=time.monotonic()+.05;self.dirty=True
        if self.sig() in self.cache:self.manual_sig=self.sig();self.native=self.cache[self.sig()];self.dirty=False
        self.refresh()
    def reset(self):self.project_span=None;self.best=None;self.fit_window=None;self.result_note='';self.set_params(self.initial)
    def engine_dialog(self):
        p=self.w.file('选择串行 FDMNES 程序',[('FDMNES Windows','*.exe'),('所有文件','*.*')] if os.name=='nt' else [('所有文件','*')])
        if not p:return
        try:
            self.exe=engine_path(p);STATE.mkdir(exist_ok=True);CONF.write_text(str(self.exe),encoding='utf8')
            self.mark_dirty()
        except (OSError,ValueError) as e:self.w.message(str(e),True)
    def need_engine(self):
        if not self.exe:self.engine_dialog()
        return bool(self.exe)
    def open_structure(self):
        p=self.w.file('选择结构',[('结构','*.cif *.vasp *.xyz POSCAR CONTCAR'),('所有文件','*.*')])
        if p:self.read_structure(p)
    def read_structure(self,p):
        if self.job:return
        try:
            path=Path(p);check(path.stat().st_size<=2500000,'结构文件过大')
            data=path.read_bytes();text=decode(data);model=structure(text);self.struct_sha=digest(data)
            self.struct_path=path;self.struct_text=text;self.struct=model;self.config={}
            if self.batch is not None or self.project_span:
                self.project_span=None
                self.sim=None;self.batch=None;self.batch_dir=None;self.kernel=None;self.native=None
                self.best=None;self.fit_window=None;self.cache={};self.result_note='';self.failure=None
            self.awaiting_exp=bool(self.automatic.get() and not self.exp)
            self.note='已读取结构，请选择吸收原子。';self.refresh()
            if not self.awaiting_exp:self.choose_site()
        except (OSError,ValueError) as e:self.w.message(str(e),True)
    def change_profile(self,profile):
        self.profile=profile;self.automatic.set(1)
        self.targets=[];self.labels=[];self.exp=None;self.best=None;self.fit_window=None
        self.expname.choices(['请导入实验谱'])
        if self.batch or self.project_span:
            self.sim=None;self.native=None;self.kernel=None;self.dirty=False
        self.project_span=None;self.batch=None;self.batch_dir=None
        self.failure=None;self.result_note='';self.note='请重新导入实验谱。'
        self.refresh()

    def project_columns(self,targets):
        d=Window('选择项目样品',420,162,self.w)
        choices=[f"第 {a.meta['column']} 列 · {a.meta['sample']}"+('（参考）' if a.meta['reference'] else '') for a in targets]
        choices.append('全部样品（不含参考）')
        d.label('保留原能量和归一化强度').place(16,10,385,28)
        box=d.combo(choices);box.place(16,45,385,30)
        box.set(next(v for v,a in zip(choices,targets) if not a.meta['reference']))
        def accept():
            i=choices.index(box.get());d.close()
            self.set_targets([targets[i]] if i<len(targets) else [a for a in targets if not a.meta['reference']],[])
        d.button('导入',accept).place(16,96,385,40)

    def xas_dialog(self):
        if self.job:return
        d=Window('Pd K 项目',510,306,self.w)
        d.label('当前项目 · '+self.profile['profile'] if self.profile else '载入外部配置后，再导入实验原表或已核验的两列谱。').place(16,10,480,28)
        def configure():
            p=d.file('选择项目配置包',[('XAS 配置','*.zip')])
            if not p:return
            try:profile=read_profile(p)
            except Exception as e:d.message('无法读取项目配置。'+str(e),True);return
            d.close();self.change_profile(profile)
        def disable():
            d.close();self.change_profile(None)
        def search():
            d.close()
            self.dual_search()
        def review():
            def select(title):
                p=d.file(title,[('JSON','*.json')])
                if not p:return None
                p=Path(p);check(p.stat().st_size<=4000000,'结果文件过大')
                return json.loads(p.read_text(encoding='utf-8-sig'))
            try:
                x=select('选择近边 xanes.json')
                if x is None:return
                e=select('选择外部 exafs.json')
                if e is None:return
                r=joint(x,e,self.profile)
                folder=make_folder('review');save(folder/'joint.json',r)
                self.last_folder=folder;self.refresh()
                pct=lambda v:'未检验' if v is None else f'{v:.4f}%'
                flag=lambda b:{True:'通过',False:'未过',None:'未判定'}[b]
                shells='、'.join(k+' '+pct(v) for k,v in r['shell_R_pct'].items())
                choices=[]
                for key,title in [('lowest','最低'),('selected','合格')]:
                    row=x.get(key)
                    if row and row.get('extended_pct') is not None:
                        choices.append(f"{title} {pct(row['extended_pct'])} · 峰差 {row.get('peak_diff_eV')} eV")
                d.message(f"{r['sample']} · 联合初筛 {flag(r['joint_screen'])}\n"
                          f"近边长窗 {pct(r.get('extended_pct'))} · {flag(r['xanes_pass'])}\n"
                          f"有效壳层 R   {shells or '未检验'}\n"
                          f"完整结构 R   {pct(r['structure_R_pct'])} · {flag(r['structure_pass'])}\n\n"
                          +'\n'.join(choices)+'\n'+r['decision']+'\n'+'\n'.join(r['review'])+'\n结果目录已保存 joint.json')
            except Exception as err:d.message('未合并结果。'+str(err),True)
        def details():
            info=self.best['pd'];row=self.best['best']
            fmt=lambda n:'—' if n is None else f'{n:.4f}%'
            err=lambda k:fmt((info[k] or {}).get('nrmse'))
            d.message(f"本地搜索记录 · {info['evaluated']} 个长窗候选\n"
                      f"基线 {err('baseline')} · 最低 {err('lowest')} · 合格 {err('selected')}\n"
                      f"短窗独立重拟 {fmt(info['short_refit_pct'])} · 固定长窗解 {fmt(info['short_fixed_pct'])}\n"
                      f"通用窗口固定参数 {fmt(info['studio_fixed_pct'])}\n"
                      f"肩部 {fmt(row['shoulder_pct'])} · 峰后 {fmt(row['post_pct'])}\n"
                      f"主峰差 {row['peak_diff_eV']} eV · 高差 {row['delta_mu']:.5g}\n"
                      f"ΔE {row['shift']:.4f} eV · 额外 σ {row['extra_sigma_eV']:.4f} eV\n"
                      f"比例 {row['scale']:.5g} · 偏置 {row['offset']:.5g}\n"
                      +'、'.join(row['reasons'])+('  参数触界 '+', '.join(row['boundary']) if row['boundary'] else ''))
        d.button('载入配置 ZIP',configure).place(16,50,232,38)
        b=d.button('退出项目',disable);b.place(258,50,232,38);b.enable(bool(self.profile))
        b=d.button('已有原谱 · 双窗搜索',search);b.place(16,102,232,38)
        b.enable(bool(self.profile and self.exp and (self.exp.meta or {}).get('verified') and self.sim and self.sim.raw and not self.batch))
        b=d.button('查看搜索记录',details);b.place(258,102,232,38);b.enable(bool(self.best and self.best.get('pd')))
        b=d.button('联合判读 · 选择 XANES 和 EXAFS 结果',review);b.place(16,154,474,40);b.enable(bool(self.profile))
        d.label('独立导入的原谱仅用于近边。联合判读要求结构与位点可核验。').place(16,210,480,27)
        d.label('切换配置会清空当前实验选择，已保存的结果保留。').place(16,243,480,27)

    def mode_changed(self):
        self.awaiting_exp=False
        self.note='自动识别实验谱、计算结构并搜索卷积。' if self.automatic.get() else '手动选择数据列和计算参数。'
        self.refresh()

    def choose_site(self):
        if self.job:return
        if not self.automatic.get():self.calc_dialog();return
        if not self.struct:return
        if not self.exp:
            self.awaiting_exp=True;self.open_spectrum('exp');return
        try:
            for a in self.targets:
                if 'derivative_e0' not in (a.meta or {}):
                    a.meta=prepare(a,True).meta
        except ValueError as e:
            self.w.message(str(e)+'。可关闭自动拟合后使用计算设置。',True);return
        m=self.struct
        candidates={sym for sym,_ in m['atoms']}
        matched={s for s in candidates if any(match_edge(s,a.meta['e0']) for a in self.targets)}
        indices=sorted(range(len(m['atoms'])),key=lambda k:m['atoms'][k][0] not in matched)
        names=[f"{i+1} · {m['atoms'][i][0]}     "+'   '.join(f'{v:.4f}' for v in m['atoms'][i][1]) for i in indices]
        d=Window('选择吸收原子',540,277,self.w)
        d.label('原子编号 · 元素     '+('分数坐标' if m['cell'] else '笛卡尔坐标 (Å)')).place(18,10,505,25)
        info=d.label('');details=d.label('')
        def selected():return indices[names.index(site.get())]+1
        def update():
            try:
                plan=make_plan(m,selected(),self.targets)
                opt=plan['options'];n=len(plan['indices'])
                info.set(f"{plan['symbol']} {opt['edge']} 边  ·  Green  ·  {opt['radius']:g} Å  ·  −30 至 {opt['grid'].split()[-1]} eV")
                details.set(f"计算 1 次，独立拟合 {n}/{len(self.targets)} 组实验谱。")
                go.enable(True)
            except ValueError as e:
                info.set(str(e));details.set('可选择其他位点，或进入手动设置。');go.enable(False)
        def submit():
            plan=make_plan(m,selected(),self.targets)
            self.config=plan['options'];d.close()
            if self.need_engine():
                self.start('auto',dict(structure=self.struct_text,options=self.config,plan=plan,
                    structure_sha256=self.struct_sha,targets=self.targets,excluded=self.skipped+plan['excluded'],name=self.struct_path.name))
        def advanced():
            self.config['site']=selected()
            edge=match_edge(m['atoms'][selected()-1][0],self.exp.meta['e0'])
            if edge:self.config['edge']=edge
            d.close();self.calc_dialog()
        site=d.combo(names,update);site.place(18,42,504,33)
        if 'site' in self.config:site.set(names[indices.index(self.config['site']-1)])
        info.place(18,86,505,34);details.place(18,125,505,32)
        d.label('双窗独立搜索 ΔE 和额外高斯 σ，长窗按主峰和高差筛选。' if self.exp.meta.get('verified') else '本地搜索 ΔE、Gamma_max、Gaussian，自动应用每组最低误差参数。').place(18,159,505,28)
        d.button('手动设置',advanced).place(18,207,133,42)
        go=d.button('开始自动拟合',submit);go.place(162,207,360,42)
        update()

    def set_targets(self,targets,skipped):
        if self.batch is not None or self.project_span:
            self.project_span=None;self.fit_window=None;self.best=None;self.note='';self.result_note=''
            self.set_params(self.initial)
        self.targets=targets;self.skipped=skipped
        self.batch=None;self.batch_dir=None
        self.labels=[]
        for i,a in enumerate(targets):
            meta=a.meta or {}
            label=meta.get('label') or a.name
            energy=f"   ·   E₀ {meta['e0']:.2f} eV" if meta.get('e0') else ''
            self.labels.append((f"{i+1}/{len(targets)}   " if len(targets)>1 else '')+label+energy)
        if not self.sim:self.fit_window=None
        self.expname.choices(self.labels)
        self.switch_target()
        if self.awaiting_exp and self.struct and self.automatic.get():
            self.awaiting_exp=False;self.choose_site()

    def switch_target(self):
        if self.job or not self.targets or self.expname.get() not in self.labels:return
        index=self.labels.index(self.expname.get())
        if self.project_span:self.fit_window=None
        self.project_span=None
        self.exp=self.targets[index];self.best=None;self.failure=None
        meta=self.exp.meta or {}
        self.note=('已识别 %d 组实验谱，选择吸收原子后分别拟合。'%len(self.targets)
                   if len(self.targets)>1 else '实验谱已就绪。')
        self.result_note=meta.get('detail') or meta.get('signal','')
        if meta.get('normalization')=='linear':self.result_note='已按边前与边后直线归一化'
        if meta.get('normalization')=='appears normalized':self.result_note='谱形接近归一化，保留原始强度'
        if self.skipped:self.result_note+=f' · 跳过 {len(self.skipped)} 条记录'
        if self.batch is not None:
            row=next((r for r in self.batch['fits'] if r['index']==index),None)
            self.fit_window=None
            if not row:
                self.set_params(self.initial)
                self.failure='本组未自动拟合。请查看结果目录中的 skipped.txt。'
            else:
                try:
                    best=json.loads((self.batch_dir/row['folder']/'fit.json').read_text(encoding='utf8'))
                    self.install_search(best,True)
                except (OSError,ValueError) as e:self.failure='读取拟合记录失败：'+str(e)
        self.refresh()

    def install_search(self,best,adopt=False):
        pd=best.get('pd');self.project_span=pd['span'] if pd else None
        self.best=best;self.fit_window=tuple(best['window'])
        for name,y,inp,out in [('params','local','input','output'),('initial','initialLocal','initialInput','initialOutput')]:
            key=tuple(best[name][k] for k in LIMITS if k!='shift')
            self.cache[key]=dict(y=best[y],input=best[inp],output=best[out],backend='local',native_calls=0)
        if pd:
            self.auto.set(1);self.set_params(best['params'])
            row=best['best']
            title={'passed':'已选合格解','no_pass':'无合格解，仅预览最低解','diagnostic':'参考谱，仅供诊断'}[pd['status']]
            self.note=f"{title} · 长窗最低 {pd['lowest']['nrmse']:.3f}% · 当前 {row['nrmse']:.3f}% · 短窗独立拟合 {pd['short_refit_pct']:.3f}%"
            self.result_note=' · '.join(row['reasons']+(['参数触界 '+', '.join(row['boundary'])] if row['boundary'] else [])
                              +(['展宽余量偏小'] if pd['margin_warning'] else [])+['详见 Pd K 项目'])
            return
        if adopt:
            self.auto.set(1);self.set_params(best['params'])
        elif self.sig() in self.cache:
            self.native=self.cache[self.sig()];self.manual_sig=self.sig();self.dirty=False
        self.note='搜索 %d 组 · NRMSE %.3f%% → %.3f%%。'%(best['count'],best['initial']['nrmse'],best['best']['nrmse'])
        if adopt:
            self.note=f"已拟合 {len(self.batch['fits'])}/{len(self.targets)} 组谱 · "+self.note+'已应用。'
        else:self.note+='可采用最优。'
        self.result_note='触及搜索边界：'+', '.join(label for k,label,*_ in PARAMS if k in best['boundary']) if best['boundary'] else ''
        if adopt and best.get('near_boundary'):
            self.result_note+='  接近边界：'+', '.join(label for k,label,*_ in PARAMS if k in best['near_boundary'])
        if adopt and self.batch.get('width_source')=='Pd K preset':self.result_note+='  Gamma_hole 使用 Pd K 预设 6.24 eV'
        if adopt and self.batch['excluded']:self.result_note+=f" · 跳过 {len(self.batch['excluded'])} 条，见 skipped.txt"

    def drop(self,p):
        if self.job:return
        path=Path(p);low=path.name.lower()
        if low.endswith(('.cif','.vasp','.xyz')) or low in ('poscar','contcar'):self.read_structure(p)
        elif low.endswith(('.prj','.prj.gz','.norm','.xmu')):self.read_spectrum(p,'exp')
        elif low.endswith('.zip') or '_conv' in low or low=='result.txt':self.read_spectrum(p,'sim')
        elif self.automatic.get() and low.endswith(('.csv','.dat','.txt','.tsv')):
            try:
                with path.open('rb') as f:head=decode(f.read(2048))
                slot='sim' if re.search(r'=\s*E_edge|<xanes>',head,re.I) else 'exp'
                self.read_spectrum(p,slot)
            except (ValueError,OSError) as e:self.w.message(str(e),True)
        else:
            d=Window('选择数据类型',360,118,self.w)
            d.label(path.name).place(12,8,336,30)
            def chosen(slot):d.close();self.read_spectrum(p,slot)
            d.button('实验谱',lambda:chosen('exp')).place(14,52,160,38)
            d.button('理论谱',lambda:chosen('sim')).place(187,52,160,38)
    def calc_dialog(self):
        if self.job:return
        if not self.struct:self.open_structure();return
        d=Window('计算设置',530,570,self.w);m=self.struct
        sites=[f'{i+1} · {s}' for i,(s,r) in enumerate(m['atoms'])]
        site=d.combo(sites);edge=d.combo(['K','L1','L2','L3']);method=d.combo(['Green','FDM'])
        radius=d.entry(self.config.get('radius',DEFAULT_RADIUS));grid=d.entry(self.config.get('grid','-20 0.5 60'))
        first=next((v for v in sites if v.endswith(' · Pd')),sites[0]);site.set(sites[self.config['site']-1] if 'site' in self.config else first)
        edge.set(self.config.get('edge','K'));method.set(self.config.get('method','Green'))
        fields(d,[('吸收位点',site),('吸收边',edge),('计算方法',method),('Radius (Å)',radius),('Range (eV)',grid)],width=530)
        tags={k:d.check(k,self.config.get(k,False)) for k in ('SCF','Relativism','Quadrupole','Hedin')}
        for i,c in enumerate(tags.values()):c.place(16+(i%2)*252,222+(i//2)*36,246,31)
        screen=d.entry(self.config.get('screen',''));fields(d,[('Screening（可空）',screen)],start=298,width=530)
        hint=d.label('默认兼容 2025 版 FDMNES。Green 计算较快。');hint.place(16,341,500,30)
        near=d.label('');near.place(16,374,500,50)
        def options():return dict(site=int(site.get().split(' · ')[0]),edge=edge.get(),method=method.get(),radius=float(radius.get()),grid=grid.get(),screen=screen.get(),**{k:bool(c.get()) for k,c in tags.items()})
        def neighbor():
            try:
                o=options();render(m,o);ns=neighborhood(m,o['site'],o['radius'])
                near.set('半径内：'+(' / '.join(f"{v['element']}×{v['n']} ({v['nearest']:.2f} Å)" for v in ns[:5]) if ns else '无或过多'))
            except Exception as e:near.set(str(e))
        def inp():
            try:
                r=render(m,options());p=d.file('保存 FDMNES 输入',[('TXT','*.txt')],True,'input.txt')
                if p:Path(p).write_text(r['input'],encoding='ascii')
            except Exception as e:d.message(str(e),True)
        def submit():
            try:
                opt=options();render(m,opt)
                self.config=opt
                d.close()
                if self.need_engine():self.start('run',dict(structure=self.struct_text,options=opt,name=self.struct_path.name))
            except Exception as e:self.w.message(str(e),True)
        d.button('检查局部配位',neighbor).place(16,432,150,32)
        d.button('保存输入文件',inp).place(177,432,155,32)
        d.button('提交计算',submit).place(16,491,498,45)
        neighbor()
    def open_spectrum(self,slot):
        p=self.w.file('选择实验谱' if slot=='exp' else '选择理论谱',[('光谱与工程','*.prj *.gz *.norm *.csv *.txt *.dat *.xmu *.zip'),('所有文件','*.*')])
        if p:self.read_spectrum(p,slot)
    def read_spectrum(self,p,slot):
        if self.job:return
        try:
            item=load(p,slot)
            if slot=='exp' and self.automatic.get():
                if self.profile:
                    check('rows' in item,'项目模式需规范实验表。其他数据请先退出项目模式')
                    targets=matched_targets(item,p,self.profile)
                    if len(targets)==1:self.set_targets(targets,[])
                    else:self.project_columns(targets)
                    return
                try:targets,skipped=read_experiments(item)
                except ValueError as e:
                    item['reason']=str(e)
                    if 'groups' in item:self.group_dialog(item,slot)
                    else:self.table_dialog(item,slot)
                    return
                self.set_targets(targets,skipped);return
            if 'spectrum' in item:self.accept_spectrum(slot,item['spectrum'],item.get('params'),window=item.get('window'),native=item.get('native'));return
            if 'groups' in item:self.group_dialog(item,slot);return
            if not item['ask']:self.accept_spectrum(slot,from_table(item,item['i'],item['j'],item['axis']));return
            self.table_dialog(item,slot)
        except Exception as e:self.w.message('未替换原数据。\n'+str(e),True)
    def group_dialog(self,item,slot):
        d=Window('选择 Athena 谱组',560,300,self.w)
        labels=[f"{i+1} · {g['label']}" for i,g in enumerate(item['groups'])]
        def ix():return labels.index(group.get())
        def update():
            g=item['groups'][ix()]
            energy.choices(g['header'][:2]);energy.set(g['header'][1])
            intensity.choices(g['header'][2:]);intensity.set(g['header'][g['y']])
            note.set(f"工程能量已平移 {g['shift']} eV；E₀ = {g['e0']} eV")
            info.set(g['detail']+(f"；跳过 {item['skipped']} 条" if item['skipped'] else ''))
        group=d.combo(labels,update);energy=d.combo([]);intensity=d.combo([])
        fields(d,[('谱组',group),('能量列',energy),('强度列',intensity)],width=560)
        note=d.label('');note.place(16,141,528,30)
        info=d.label('');info.place(16,174,528,38)
        def apply():
            try:
                g=item['groups'][ix()];a=from_group(item,ix(),g['header'].index(energy.get()),g['header'].index(intensity.get()))
                d.close();self.accept_spectrum(slot,a)
            except Exception as e:d.message(str(e),True)
        d.button('应用',apply).place(16,235,528,38);update()
    def table_dialog(self,item,slot):
        d=Window('读取光谱',560,355,self.w)
        labels=[f'{k+1} · {s}' for k,s in enumerate(item['header'])]
        x=d.combo(labels);x.set(labels[item['i']]);y=d.combo(labels);y.set(labels[item['j']])
        axis=d.combo(['请选择','eV','keV','相对 eV']);axis.set(item['axis'] or '请选择')
        ref=d.entry('');fields(d,[('能量列',x),('强度列',y),('能量坐标',axis),('E_edge (eV)',ref)],width=560)
        d.label(item.get('reason','相对能量须加对应原谱的 E_edge；绝对能量无需参考点。')).place(16,178,530,31)
        def read_edge():
            p=d.file('选择对应 FDMNES 原谱')
            if not p:return
            try:
                a=Path(p).read_text(encoding='ascii');_,_,m=output(a,True);ref.set(m[0]);axis.set('相对 eV')
            except Exception as e:d.message(str(e),True)
        def apply():
            try:
                a=from_table(item,labels.index(x.get()),labels.index(y.get()),axis.get(),float(ref.get()) if axis.get()=='相对 eV' else None)
                d.close();self.accept_spectrum(slot,a)
            except Exception as e:d.message(str(e),True)
        d.button('从原谱读取 E_edge',read_edge).place(16,219,240,34)
        d.button('应用',apply).place(16,279,528,43)
    def accept_spectrum(self,slot,a,params=None,gh=None,window=None,native=None):
        kernel=Kernel(a.raw) if slot=='sim' and a.raw else None
        self.note='';self.failure=None;self.best=None;self.result_note=''
        if slot=='exp':
            self.set_targets([a],[]);return
        self.batch=None;self.batch_dir=None
        self.fit_window=window;self.project_span=None
        if params and params.get('projectSpan'):
            if self.exp and points_digest(self.exp)==params.get('pointsDigest'):
                self.project_span=params['projectSpan']
                self.result_note='已恢复项目评分 · 正比例与偏置'
            else:self.result_note='未匹配保存时的实验点，暂用通用评分。请先导入原实验谱再打开方案。'
        self.sim=a;self.cache={};self.native=None;self.manual_sig=None;self.kernel=kernel
        self.initial=defaults(a.raw,gh)
        if params:
            self.initial.update({k:params[k] for k in LIMITS});self.auto.set(int(params.get('auto',True)))
        if a.raw and gh is None and params is None:self.result_note='Gamma_hole 初值请按吸收边核对'
        if native:self.cache[tuple(self.initial[k] for k in LIMITS if k!='shift')]=native
        self.set_params(self.initial)
        if native:self.note='已恢复保存的原生卷积结果。';self.refresh()
    def window_dialog(self):
        if not self.exp and not self.sim:return
        d=Window('拟合能区 (eV)',450,190,self.w)
        a=self.fit_window or ((self.sim.x[0]+self.params['shift'],self.sim.x[-1]+self.params['shift']) if self.sim else (self.exp.x[0],self.exp.x[-1]))
        l=d.entry(a[0]);h=d.entry(a[1]);fields(d,[('起点',l),('终点',h)],width=450)
        def clear():self.best=None;self.project_span=None;self.note='';self.result_note='';self.fit_window=None;d.close();self.refresh()
        def apply():
            try:
                lo,hi=float(l.get()),float(h.get());check(math.isfinite(lo) and math.isfinite(hi) and lo<hi,'起点必须小于终点')
                self.best=None;self.project_span=None;self.note='';self.result_note='';self.fit_window=(lo,hi);d.close();self.refresh()
            except Exception as e:d.message(str(e),True)
        d.button('自动能区',clear).place(16,113,200,40);d.button('应用',apply).place(231,113,200,40)
    def project_search(self):
        return bool(self.automatic.get() and self.profile and self.exp and (self.exp.meta or {}).get('verified'))

    def dual_search(self):
        source=dict(structure_sha256=None,sites=[],absorber_count=None)
        # Only an automatic job for this raw spectrum can establish provenance.
        if self.batch and self.batch.get('raw')==self.sim.raw and self.best and self.best.get('pd'):
            source={k:self.best['pd'].get(k) for k in ('structure_sha256','sites','absorber_count','options')}
        self.start('search',dict(raw=self.sim.raw,exp=self.exp,pd_source=source))

    def search_dialog(self):
        if not self.exp or not self.sim or not self.sim.raw:return
        if self.project_search():self.dual_search();return
        d=Window('搜索卷积参数',550,540,self.w)
        bounds={}
        d.label('选中参数').place(16,12,180,30);d.label('最小值').place(218,12,125,30);d.label('最大值').place(383,12,125,30)
        for i,(k,label,l,h,step,v) in enumerate(PARAMS):
            p=self.params[k];span=5 if k=='shift' else 8 if k=='gm' else 1 if k=='gs' else (h-l)*.2
            on=d.check(label,k in ('shift','gm','gs'));lo=d.entry(format(max(l,p-span),'.8g'));hi=d.entry(format(min(h,p+span),'.8g'))
            yy=48+i*41;on.place(16,yy,188,31);lo.place(218,yy,132,30);hi.place(383,yy,132,30);bounds[k]=(on,lo,hi)
        d.label('搜索轮数').place(16,345,180,30);rounds=d.combo(['1','2','3']);rounds.set('3');rounds.place(218,345,132,30)
        d.label('本地快速搜索 · 固定共同能窗和自动缩放，不调用 FDMNES。').place(16,388,518,32)
        def submit():
            try:
                b={k:[float(lo.get()),float(hi.get())] for k,(on,lo,hi) in bounds.items() if on.get()}
                check(b,'至少选中一个参数')
                for k,(lo,hi) in b.items():
                    a,z=LIMITS[k];check(a<=lo<=self.params[k]<=hi<=z and lo<hi,k+' 范围须包含当前值')
                sl,sh=b.get('shift',[self.params['shift']]*2)
                l=max(self.exp.x[0],self.sim.x[0]+sh);h=min(self.exp.x[-1],self.sim.x[-1]+sl)
                if self.fit_window:l=max(l,self.fit_window[0]);h=min(h,self.fit_window[1])
                check(l<h and sum(l<=x<=h for x in self.exp.x)>=8,'搜索公共能窗不足 8 点，请缩小平移范围')
                payload=dict(raw=self.sim.raw,exp=dict(name=self.exp.name,x=self.exp.x,y=self.exp.y,meta=self.exp.meta),params=dict(self.params),window=[l,h],bounds=b,rounds=int(rounds.get()))
                d.close();self.auto.set(1);self.start('search',payload)
            except Exception as e:d.message(str(e),True)
        d.button('开始搜索',submit).place(16,453,518,48)
    def verify(self):
        if self.job or not self.sim or not self.sim.raw or self.invalid:return
        if self.need_engine():self.start('verify',dict(raw=self.sim.raw,params=dict(self.params)))
    def start(self,kind,payload):
        if self.job or (kind!='search' and not self.exe):return
        try:
            folder=make_folder(kind);job=Job(self.exe,folder,kind,payload)
            self.job=job;self.done=None;self.failure=None
            if kind in ('search','auto','run'):
                self.best=None;self.result_note='';self.note=''
                if kind!='search' and (self.batch or self.project_span):
                    self.batch=None;self.batch_dir=None
                    self.project_span=None;self.fit_window=None
                    self.sim=None;self.kernel=None;self.native=None;self.cache={};self.dirty=False
                elif 'pd_source' in payload:
                    self.project_span=None;self.fit_window=None;self.set_params(self.initial)
            self.last_folder=folder
            signature=self.sig()
            def task():
                if kind=='verify':
                    try:job.state['message']='FDMNES 原生复核';job.result=job.manual();job.alive();job.state.update(status='done',message='已完成');save(folder/'result.json',job.result)
                    except Stopped:job.state.update(status='stopped',message='已停止')
                    except BaseException as e:job.state.update(status='failed',message=str(e))
                else:
                    try:job.run()
                    except Exception as e:job.state.update(status='failed',message=str(e))
                self.done=(job,signature)
            self.thread=threading.Thread(target=task,daemon=True);self.thread.start();self.refresh()
        except Exception as e:self.job=None;self.w.message(str(e),True)
    def tick(self):
        try:
            if self.done:
                j,sig=self.done;self.done=None;self.job=None
                status=j.state.get('status')
                if status=='done':
                    if j.kind=='verify':
                        previous=compare(self.exp,self.sim,self.kernel.curve(self.params),self.params,self.fit_window,bool(self.auto.get()),self.project_span) if self.exp and self.kernel else None
                        if sig==self.sig():
                            self.native=j.result;self.manual_sig=sig;self.dirty=False
                        self.note='复核完成，当前显示原生 FDMNES 卷积结果。'
                        self.redraw()
                        if previous and previous.get('nrmse') is not None and self.fit and self.fit.get('nrmse') is not None:
                            save(j.folder/'verification.json',dict(local_pct=previous['nrmse'],native_pct=self.fit['nrmse'],
                                window=self.fit['window'],params=self.params,projectSpan=self.project_span))
                            self.note='复核完成：本地 NRMSE %.3f%%，原生 %.3f%%。'%(previous['nrmse'],self.fit['nrmse'])
                    elif j.kind in ('run','auto'):
                        r=j.result;x,y,m=output(r['raw'],True)
                        self.accept_spectrum('sim',Spectrum(r['name'],[v+m[0] for v in x],y,r['raw'],dict(edge=m[0],z=m[1])),gh=r.get('gh'))
                        self.note='结构计算完成，可本地调参。'
                        if j.kind=='auto':
                            if r['fits']:
                                self.batch=r;self.batch_dir=j.folder
                                index=self.labels.index(self.expname.get())
                                if not any(row['index']==index for row in r['fits']):index=r['fits'][0]['index']
                                self.expname.set(self.labels[index]);self.switch_target()
                            else:
                                self.note='原谱计算完成，未自动拟合。请查看 skipped.txt。'
                                self.result_note=r['excluded'][0] if r['excluded'] else ''
                    else:self.install_search(j.result)
                else:
                    self.last_folder=j.folder;self.failure=j.state.get('message','运行异常')
                    self.dirty=False
                    if status=='failed':self.w.message(self.failure+'\n\n结果目录：\n'+str(j.folder),True)
                self.refresh()
            if self.job:
                st=self.job.state
                n,total=st.get('n',0),st.get('total',0)
                self.status.set(st.get('message','')+(f'  {n}/{total}' if total else ''))
            elif self.dirty and not self.invalid and self.sim and self.sim.raw and not self.unfitted_group() and time.monotonic()>=self.pending_at:
                self.dirty=False
                if self.curve() is None:
                    try:
                        sig=self.sig();r=self.kernel.result(self.params)
                        self.cache[sig]=r
                        if len(self.cache)>24:self.cache.pop(next(iter(self.cache)))
                        self.native=r;self.manual_sig=sig
                        if not self.note:self.note='可直接搜索，或对当前参数进行原生复核。'
                    except Exception as e:self.failure=str(e)
                    self.refresh()
        finally:self.w.after(70,self.tick)
    def apply_best(self):
        if self.best:
            restore=all(abs(self.params[k]-self.best['params'][k])<1e-9 for k in LIMITS) and bool(self.auto.get())
            self.auto.set(1);self.fit_window=tuple(self.best['window'])
            self.set_params(self.best['initial'] if restore else self.best['params'])
            self.note='已恢复搜索前的参数。' if restore else '已采用搜索最低误差组。'
            if self.best.get('pd'):
                self.note='已恢复项目基线。' if restore else ('已采用合格解。' if self.best['pd']['selected'] else '最低解仅供诊断。')
            self.refresh()
    def stop(self):
        if self.job:self.job.abort.set();self.dirty=False;self.note='正在停止…'
    def close(self):
        if self.job:
            if not self.w.confirm('计算仍在运行，停止并退出？'):return False
            self.job.abort.set()
            if self.thread:self.thread.join(timeout=6)
        return True
    def open_folder(self):
        if self.last_folder:
            try:show_folder(self.last_folder)
            except OSError:self.w.message(str(self.last_folder))
    def export(self):
        if not self.fit:return
        p=self.w.file('导出当前对比',[('CSV','*.csv')],True,'comparison-native.csv' if self.native and self.native.get('backend')=='native' else 'comparison-local.csv' if self.sim and self.sim.raw else 'comparison.csv')
        if p:
            try:Path(p).write_text(csv_data(self.fit),encoding='utf-8-sig')
            except OSError as e:self.w.message(str(e),True)
    def bundle(self):
        if self.curve() is None or not self.sim.raw:return
        p=self.w.file('保存卷积方案',[('ZIP','*.zip')],True,'FDMNES-convolution.zip')
        if not p:return
        f=self.fit;backend=self.native.get('backend','local')
        with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
            for name,txt in [('raw.txt',self.sim.raw),('conv.txt',self.native['input']),('result.txt' if backend=='native' else 'preview_local.txt',self.native['output']),('fdmfile.txt','1\nconv.txt\n')]:z.writestr(name,txt)
            z.writestr('settings.json',json.dumps(dict(params=dict(self.params,auto=bool(self.auto.get())),backend=backend,native_calls=self.native.get('native_calls',0),engine=self.exe.name if self.exe else '',experiment=self.exp.name if self.exp else None,athena=self.exp.meta if self.exp else None,scale=f['scale'] if f else None,offset=f['offset'] if f else None,projectSpan=self.project_span,pointsDigest=points_digest(self.exp),comparisonWindow=list(f['window']) if f else None),ensure_ascii=False,indent=2))
            if f:z.writestr('comparison.csv',csv_data(f))

def main():
    a=App();a.w.run()
if __name__=='__main__':
    try:main()
    except Exception:
        msg=traceback.format_exc()
        try:
            STATE.mkdir(exist_ok=True);(STATE/'startup.log').write_text(msg,encoding='utf8')
        except OSError:pass
        if os.name=='nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'启动失败，请查看 .fdmnes-studio/startup.log\n'+msg[-400:],'FDMNES Studio',16)
        else:print(msg,file=sys.stderr)
        sys.exit(1)
