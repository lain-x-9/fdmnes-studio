"""Read locally supplied spectrum tables and Athena data arrays. No project code is executed."""
import hashlib, base64, gzip, io, json, math, re, zipfile, zlib
from structures import check,render,structure
from engine import output, LIMITS, conv_input

MAX_UNPACK=32000000
def decode(buf):
    if buf.startswith((b'\xff\xfe',b'\xfe\xff')):return buf.decode('utf-16')
    sample=buf[:2048]
    if b'\x00' in sample:
        for i,enc in ((1,'utf-16-le'),(0,'utf-16-be')):
            if sample[i::2].count(0)>.50*len(sample[i::2]) and len(buf)%2==0:
                return buf.decode(enc).lstrip('\ufeff')
        if b'\0' not in buf.rstrip(b'\0') and buf.rstrip(b'\0'):return decode(buf.rstrip(b'\0'))
        raise ValueError('未识别的二进制格式。可导入 Athena .prj、已卷积 TXT、CSV 或 Studio 方案 ZIP。')
    for enc in ('utf-8-sig','gb18030','cp1252'):
        try:return buf.decode(enc)
        except UnicodeDecodeError:pass
    return buf.decode('utf8','replace')

def numeric(value,default=None):
    try:x=float(str(value).replace('D','e').replace('d','e'))
    except (ValueError,TypeError):return default
    return x if math.isfinite(x) else default

def tokens(text):
    # The legacy args list may contain quoted strings with commas, and nested titles.
    buf=[];quote=None;depth=0;escaped=False
    for c in text:
        if quote:
            if escaped:buf.append(c if c in (quote,'\\') else '\\'+c);escaped=False
            elif c=='\\':escaped=True
            elif c==quote:quote=None
            else:buf.append(c)
        elif c in "'\"":quote=c
        elif c in '[({':depth+=1
        elif c in '])}':depth-=1
        elif c==',' and depth==0:
            yield ''.join(buf).strip();buf=[]
        else:buf.append(c)
    check(not quote and not depth,'Athena 记录不完整')
    if buf or text.rstrip().endswith(("'",'"')):yield ''.join(buf).strip()

def project(text):
    check('athena project file' in text[:512].lower(),'这不是可识别的 Athena 文本工程。请确认是 Athena 的 .prj，而非其他程序的同名工程。')
    groups=[];skipped=0;points=0
    for block in re.split(r'(?m)^\s*\[record\][^\n]*',text):
        if not re.search(r'(?m)^\s*@args\s*=',block):continue
        try:
            arrays={}
            for m in re.finditer(r'(?ms)^[ \t]*@(args|x|y|norm)\s*=\s*\((.*?)\)\s*;[ \t]*(?:#[^\n]*)?\r?$',block):
                arrays[m[1]]=m[2]
            args=list(tokens(arrays['args']))
            check(len(args)%2==0,'参数不完整')
            a=dict(zip(args[::2],args[1::2]))
            typ=a.get('recordtype','mu(E)').replace(' ','').lower()
            check(typ in ('mu(e)','xmu','norm','mu','xanes','normalized','normalizedmu(e)') and not numeric(a.get('is_chi'),0),'不是能量谱')
            x,y=[[numeric(t) for t in tokens(arrays[k])] for k in ('x','y')]
            check(4<=len(x)==len(y)<=12000 and None not in x+y and min(x)>0 and all(i<j for i,j in zip(x,x[1:])),'能量或强度无效')
            if numeric(a.get('is_kev'))==1 and max(x)<200:x=[v*1000 for v in x]
            shift=numeric(a.get('bkg_eshift'),0)
            shifted=[e+shift for e in x]
            e0=numeric(a.get('bkg_e0'))
            label=(a.get('label') or a.get('name') or a.get('tag') or '谱 '+str(len(groups)+1))[:160]
            norm=None;mode=''
            if 'norm' in arrays:
                vals=[numeric(t) for t in tokens(arrays['norm'])]
                if len(vals)==len(x) and None not in vals:norm=vals;mode='工程中的 norm'
            if not norm and (numeric(a.get('is_nor'))==1 or typ.startswith('norm')):
                mode='工程标记为已归一化'
            if not mode:
                b,s,h=[numeric(a.get(k)) for k in ('bkg_int','bkg_slope','bkg_step')]
                if None not in (b,s,h) and h>1e-12 and not numeric(a.get('bkg_nvict'),0):
                    vals=[(v-(b+s*e))/h for e,v in zip(shifted,y)]
                    # Some Larch files store placeholder coefficients. Never label these as norm.
                    if all(math.isfinite(z) for z in vals) and not (b==7 and s==0 and h==1):
                        norm=vals;mode='按工程的边前直线和边跃重建 norm，未做 flatten'
            header=['原始能量 eV','工程能量 eV','工程保存的 μ(E)']
            cols=[x,shifted,y]
            if norm:header.append('norm · 归一化');cols.append(norm)
            if not mode:mode='工程未给出可用的归一化系数，使用保存的 Y 值，请核对是否已归一化'
            groups.append(dict(label=label,shift=shift,e0=e0,detail=mode,header=header,rows=list(zip(*cols)),y=len(cols)-1))
            points+=len(x)
        except (KeyError,ValueError,OverflowError):
            skipped+=1
        check(points<=400000 and len(groups)<=500,'工程较大，请在 Athena 中另存所需的谱组。')
    check(groups,'工程内没有支持的 μ(E) 谱组。请用 Athena 导出 Energy 和 norm 列，χ(k) 或 R 空间不能直接用作近边谱。')
    return dict(groups=groups,skipped=skipped)

def structure_name(name):
    name=name.lower()
    for ext in ('.cif','.xyz','.vasp'):
        if name.endswith(ext):return 'source'+ext
    if name in ('poscar','contcar'):return name.upper()
    return 'source.txt'


def saved_origin(z,settings,raw):
    # Only restore inert, fixed-name files that reproduce the submitted input.
    info=settings.get('structure')
    if not isinstance(info,dict):return None
    try:
        key='structure/'+structure_name(info['name'])
        if z.getinfo(key).file_size>2500000 or z.getinfo('structure/input.txt').file_size>3000000:return None
        original=z.read(key);inp=z.read('structure/input.txt')
        for field,data in [('structure',original),('input',inp),('raw',raw.encode('ascii'))]:
            if hashlib.sha256(data).hexdigest()!=info[field+'_sha256']:return None
        if render(structure(decode(original)),info['options'])['input'].encode('ascii')!=inp:return None
        if not isinstance(info['engine'],str) or not isinstance(info.get('revision',''),(str,type(None))):return None
        if 'revision' not in info:return None
        return info,original,inp
    except (KeyError,AttributeError,IndexError,TypeError,ValueError,OverflowError):return None


def from_zip(data,slot):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names=set(z.namelist())
        if 'xl/workbook.xml' in names:raise ValueError('这是 Excel 工作簿。请将光谱表另存为 CSV 后拖入。')
        check(len(names)<2000,'压缩包项目过多')
        def read(key):
            check(key in names and z.getinfo(key).file_size<=8000000,'方案缺少 '+key+' 或文件过大')
            return decode(z.read(key))
        if slot=='exp' and ('comparison.csv' in names or 'comparison_local.csv' in names):
            key='comparison.csv' if 'comparison.csv' in names else 'comparison_local.csv';return dict(text=read(key),name='comparison.csv')
        if {'settings.json','raw.txt'}<=names and ('result.txt' in names or 'preview_local.txt' in names) and slot=='sim':
            raw=read('raw.txt')
            x,y,m=output(raw,True)
            settings=json.loads(read('settings.json'))
            params={k:numeric(settings['params'][k]) for k in LIMITS}
            check(all(params[k] is not None and l<=params[k]<=h for k,(l,h) in LIMITS.items()),'方案参数超出范围')
            source=settings.get('width_source')
            if source in ('table','spectrum_bav.txt','manual'):params['width_source']=source
            params['auto']=settings['params'].get('auto',True) is not False
            if settings.get('projectSpan') is not None:
                span=numeric(settings['projectSpan'])
                check(span is not None and span>0,'方案极差无效')
                params['projectSpan']=span
                params['pointsDigest']=settings.get('pointsDigest')
            restored=dict(text=raw,name='raw.txt',params=params,origin=saved_origin(z,settings,raw))
            window=settings.get('comparisonWindow')
            if isinstance(window,list) and len(window)==2:
                lo,hi=map(numeric,window)
                if lo is not None and hi is not None and lo<hi:
                    restored['window']=(lo,hi)
            # A local preview can always be regenerated. Keep a verified native
            # curve only when its saved parameter set and energy grid agree.
            if settings.get('backend')=='native' and {'result.txt','conv.txt'}<=names and settings.get('native_calls',0)==1:
                try:
                    s=read('result.txt');inp=read('conv.txt');xx,yy,_=output(s)
                    check(len(xx)==len(x),'卷积谱网格长度不同')
                    check(all(abs(a-b)<.002 for a,b in zip(xx,x)) or all(abs(a-b-m[0])<.02 for a,b in zip(xx,x)),'卷积谱网格不同')
                    actual=inp.split();expected=conv_input(params).split()
                    check(len(actual)==len(expected) and all(a==b or (numeric(a) is not None and numeric(b) is not None and abs(numeric(a)-numeric(b))<1e-10) for a,b in zip(actual,expected)),'卷积参数不匹配')
                    restored['native']=dict(y=yy,input=inp,output=s,backend='native',native_calls=1,engine_version=settings.get('verification_version'))
                except (ValueError,IndexError,TypeError,KeyError):
                    pass
            return restored
        raise ValueError('请解压后选择 _conv.txt、原谱或 comparison.csv。只支持直接打开 Studio 保存的卷积方案 ZIP。')

def read_file(obj):
    name=str(obj['name'])[:500]
    data=base64.b64decode(obj['bytes'],validate=True)
    check(0<len(data)<=12000000,'请选择 12 MB 以内的非空光谱文件')
    try:
        if data.startswith(b'PK\x03\x04'):return from_zip(data,obj.get('slot'))
        if data.startswith(b'\x1f\x8b'):
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:data=f.read(MAX_UNPACK+1)
            check(len(data)<=MAX_UNPACK,'解压后的工程超过 32 MB，请只保留需要的谱组')
        if data.startswith(b'\xd0\xcf\x11\xe0'):raise ValueError('这是旧版 Excel 文件，请在 Excel 中另存为 CSV。')
        text=decode(data)
        if re.search(r'\.prj(?:\.gz)?$',name,re.I) or 'athena project file' in text[:512].lower():return project(text)
        return dict(text=text)
    except (EOFError,gzip.BadGzipFile,zlib.error,zipfile.BadZipFile,RuntimeError,UnicodeDecodeError) as err:
        raise ValueError('文件可能损坏、加密或编码不完整，请检查原文件。') from err
