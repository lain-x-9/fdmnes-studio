"""Strict, dependency-free import of explicit atom lists."""
import math
import re
import shlex
from collections import Counter
from itertools import product

DEFAULT_RADIUS = 6.0  # Å

ELEMENTS = "- H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split()
def check(ok,msg):
    if not ok: raise ValueError(msg)

def number(x):
    v=float(re.sub(r'\(\d+\)$','',str(x)).replace('D','E').replace('d','e'))
    check(math.isfinite(v) and abs(v)<1e7,'结构或参数含无效数字')
    return v

def symbol(name):
    m=re.fullmatch(r'([a-zA-Z]{1,2})(?:[\d.+_-]*)',name)
    check(m and m[1].capitalize() in ELEMENTS[1:],'无法识别元素 '+name[:20])
    return m[1].capitalize()

def dot(u,v):return sum(a*b for a,b in zip(u,v))
def cross(u,v):return [u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
def vec(s):
    a=s.split()
    check(len(a)>=3,'需要三维坐标')
    return list(map(number,a[:3]))

def poscar(text):
    lines=[v.strip() for v in text.splitlines() if v.strip()]
    check(len(lines)>=9,'POSCAR 文件不完整')
    s=lines[1].split('!')[0].split()
    check(len(s)==1,'请使用一个全局缩放因子的 POSCAR')
    s=number(s[0])
    cell=list(map(vec,lines[2:5]))
    a,b,c=cell
    recip=[cross(b,c),cross(c,a),cross(a,b)]
    volume=dot(a,recip[0])
    check(abs(volume)>1e-8 and s,'晶胞或缩放因子无效')
    if s<0:s=(-s/abs(volume))**(1/3)
    lengths=[math.sqrt(dot(v,v)) for v in cell]
    angles=[math.degrees(math.acos(max(-1,min(1,dot(cell[i],cell[j])/lengths[i]/lengths[j])))) for i,j in [(1,2),(0,2),(0,1)]]
    names=[symbol(v) for v in lines[5].split('!')[0].split()]
    counts=list(map(int,lines[6].split('!')[0].split()))
    check(len(names)==len(counts) and min(counts)>=0 and 0<sum(counts)<=10000,'VASP 5+ 元素和原子数不一致，或超出 10000 个原子')
    i=7+int(lines[7].lower().startswith('s'))
    mode=lines[i].lower()[0]
    check(mode in 'dck' and len(lines)>i+sum(counts),'请检查 Direct / Cartesian 坐标及行数')
    atoms=[]
    for name,n in zip(names,counts):
        for _ in range(n):
            i+=1
            v=vec(lines[i])
            if mode!='d':v=[dot(v,g)/volume for g in recip]
            atoms.append((name,v))
    return [v*s for v in lengths]+angles,atoms

def cif(text):
    words=[]
    for line in text.splitlines():
        check(not line.startswith(';'),'请导出仅含晶胞和位点的单结构 CIF')
        words.extend(shlex.split(line,comments=True))
    props={};loops=[];i=0;blocks=0
    while i<len(words):
        k=words[i].lower();i+=1
        if k.startswith('data_'):blocks+=1
        elif k.startswith('_'):
            props[k]=words[i];i+=1
        elif k=='loop_':
            hdr=[]
            while i<len(words) and words[i].startswith('_'):
                hdr.append(words[i].lower());i+=1
            check(hdr,'CIF 的 loop_ 为空')
            start=i
            while i<len(words) and not words[i].lower().startswith(('_','loop_','data_','stop_','save_')):i+=1
            check((i-start)%len(hdr)==0,'CIF 表格列数不一致')
            loops.append((hdr,[dict(zip(hdr,words[j:j+len(hdr)])) for j in range(start,i,len(hdr))]))
    check(blocks<=1,'请只导入一个 CIF 数据块')
    p1=False
    warn='请先用结构软件扩展为 P1 晶胞或导出 POSCAR，避免遗漏对称等价原子'
    for key in ('_space_group_it_number','_symmetry_int_tables_number'):
        if key in props:
            check(number(props[key])==1,warn);p1=True
    for key in ('_space_group_name_h-m_alt','_symmetry_space_group_name_h-m','_space_group_name_hall'):
        if key in props:
            check(''.join(props[key].lower().split())=='p1',warn);p1=True
    atoms=[]
    for hdr,rows in loops:
        for k in ('_symmetry_equiv_pos_as_xyz','_space_group_symop_operation_xyz'):
            if k in hdr:
                check(len(rows)==1 and ''.join(rows[0][k].lower().split())=='x,y,z',warn);p1=True
        if '_atom_site_fract_x' in hdr:
            for r in rows:
                check(number(r.get('_atom_site_occupancy','1'))==1,'部分占位需先构建明确占位模型')
                atoms.append((symbol(r.get('_atom_site_type_symbol') or r['_atom_site_label']),[number(r['_atom_site_fract_'+k]) for k in 'xyz']))
    check(p1,warn)
    check(atoms,'CIF 需要分数坐标 _atom_site_fract_x/y/z')
    return [number(props['_cell_'+k]) for k in ('length_a','length_b','length_c','angle_alpha','angle_beta','angle_gamma')],atoms

def structure(text):
    check(isinstance(text,str) and 0<len(text)<2500000,'请选择小于 2.5 MB 的结构文本')
    text=text.lstrip('\ufeff')
    try:
        if '_cell_length_a' in text.lower():
            cell,atoms=cif(text);fmt='CIF · P1'
        elif text.strip().splitlines()[0].strip().isdigit() and len(text.splitlines())>2 and len(text.splitlines()[2].split())>=4 and text.splitlines()[2].split()[0].isalpha():
            lines=text.strip().splitlines();n=int(lines[0]);check(n>0 and len(lines)==n+2,'仅接受单帧 XYZ，第二行为注释')
            cell=None;atoms=[(symbol(s.split()[0]),vec(s.split(maxsplit=1)[1])) for s in lines[2:]];fmt='XYZ · 非周期'
        else:
            cell,atoms=poscar(text);fmt='VASP'
    except (KeyError,IndexError,ZeroDivisionError) as e:raise ValueError('结构字段不完整，请核对晶胞、元素、坐标和格式') from e
    check(0<len(atoms)<=10000,'原子数量应在 1 到 10000 之间')
    if cell:
        check(all(0<v<10000 for v in cell[:3]) and all(0<v<180 for v in cell[3:]),'晶胞参数不合理')
        a,b,c=[math.cos(math.radians(v)) for v in cell[3:]]
        check(1+2*a*b*c-a*a-b*b-c*c>1e-10,'晶胞夹角无效')
    seen=set()
    for sym,r in atoms:
        coord=tuple(round(v,7)%1 if cell else round(v,7) for v in r)
        check(coord not in seen,'发现重合原子，请先检查结构')
        seen.add(coord)
    return dict(format=fmt,cell=cell,atoms=atoms,counts=dict(Counter(s for s,_ in atoms)))

def neighborhood(model,site,radius=DEFAULT_RADIUS):
    """Summarize all geometric neighbors within radius, including periodic images."""
    cell=model['cell'];atoms=model['atoms']
    origin=atoms[site-1][1]
    if cell:
        a,b,c=cell[:3]
        al,be,ga=map(math.radians,cell[3:])
        u,v,w=map(math.cos,(al,be,ga))
        volume_factor=math.sqrt(1+2*u*v*w-u*u-v*v-w*w)
        # Each reciprocal-vector norm bounds one fractional displacement.
        limits=[radius*math.sin(angle)/(length*volume_factor)+1e-9
                for length,angle in zip((a,b,c),(al,be,ga))]
    found={};count=0
    for i,(sym,q) in enumerate(atoms,1):
        diff=[a1-a0 for a1,a0 in zip(q,origin)]
        if cell:
            axes=[range(math.ceil(-d-lim),math.floor(-d+lim)+1) for d,lim in zip(diff,limits)]
            count+=math.prod(map(len,axes))
            if count>150000:return None
            offsets=product(*axes)
        else:offsets=[(0,0,0)]
        for image in offsets:
            if i==site and image==(0,0,0):continue
            x,y,z=[d+t for d,t in zip(diff,image)]
            if cell:
                x*=a;y*=b;z*=c
                d2=x*x+y*y+z*z+2*(x*y*w+x*z*v+y*z*u)
            else:d2=x*x+y*y+z*z
            if d2<=radius*radius+1e-8:
                found.setdefault(sym,[]).append(math.sqrt(max(0,d2)))
    return sorted([dict(element=k,n=len(vs),nearest=min(vs)) for k,vs in found.items()],
                  key=lambda r:r['nearest'])

def render(model,opts):
    atoms=model['atoms'];cell=model['cell']
    idx=int(opts['site']);edge=opts['edge'];method=opts['method']
    check(1<=idx<=len(atoms),'请选择吸收原子')
    check(edge in ['K','L1','L2','L3'] and method in ['Green','FDM'],'吸收边或计算方法不支持')
    rad=number(opts['radius']);check(1<=rad<=12,'半径须在 1–12 Å')
    grid=[number(x) for x in opts['grid'].split()]
    check(3<=len(grid)<=21 and len(grid)%2==1,'Range 格式应为 起点 步长 终点，可接更多步长和终点')
    n=1
    for i in range(0,len(grid)-1,2):
        a,step,b=grid[i:i+3]
        check(-500<=a<b<=2000 and .01<=step<=100,'能量须递增，步长为 0.01–100 eV')
        k=(b-a)/step;check(abs(k-round(k))<1e-6,'每段能量跨度须能被步长整除')
        n+=round(k)
    check(4<=n<=3500,'能量点数须在 4–3500 之间')
    seq=['Filout','spectrum','Range',' '.join('%g'%x for x in grid),'Radius',str(rad),'Edge',edge,'Absorber',str(idx)]
    if 'r_self' in opts:
        rs=number(opts['r_self'])
        check(1<=rs<=rad,'R_self 不能大于计算半径')
        seq+=['R_self',str(rs)]
    if method=='Green':seq+=['Green']
    for tag in ('SCF','Relativism','Quadrupole','Hedin'):
        if opts.get(tag) is True:seq.append(tag)
    if opts.get('screen') not in ('',None):
        s=number(opts['screen']);check(0<=s<=1,'Screening 须在 0–1 之间');seq+=['Screening',str(s)]
    seq+=['Crystal' if cell else 'Molecule']
    seq.append(' '.join('%.12g'%v for v in (cell or [1,1,1,90,90,90])))
    seq.extend('%d  '%ELEMENTS.index(s)+' '.join('%.13g'%v for v in r) for s,r in atoms)
    seq+=['Convolution','End','']
    return dict(input='\n'.join(seq),n=n,end=grid[-1],start=grid[0],site=idx,symbol=atoms[idx-1][0],edge=edge,method=method,radius=rad)

