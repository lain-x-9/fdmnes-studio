"""Build the local fast kernel or self-contained desktop packages on Linux."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parent
VERSION='0.4.2'
RUNTIMES={
    'win':('python-3.14.11-embed-amd64.zip',
           'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip',
           '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'),
    'linux':('linux.tar.gz',
             'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz',
             'af8720bd1e0d71d84f3da6cbf0d8ac93fc1bc381e868f173c880a3f134bd0b19'),
}

def run(*args, cwd=ROOT):
    subprocess.run([str(a) for a in args],cwd=cwd,check=True)

def kernel(target,windows=False):
    compiler=os.environ.get('MINGW_CC','x86_64-w64-mingw32-gcc') if windows else os.environ.get('CC','cc')
    opts=['-static'] if windows else ['-fPIC']
    run(compiler,'-O3','-shared',*opts,ROOT/'app/quickconv.c','-lm','-o',target)

def download(platform):
    name,url,expected=RUNTIMES[platform]
    cache=ROOT/'.cache';cache.mkdir(exist_ok=True)
    p=cache/name
    if not p.exists():
        tmp=p.with_suffix(p.suffix+'.part')
        with urllib.request.urlopen(url,timeout=120) as response,tmp.open('wb') as out:
            shutil.copyfileobj(response,out)
        tmp.replace(p)
    actual=hashlib.sha256(p.read_bytes()).hexdigest()
    if actual!=expected:raise ValueError(f'Runtime checksum mismatch: {p}')
    return p

def build(platform):
    base=ROOT/'build'/platform
    if base.exists():shutil.rmtree(base)
    base.mkdir(parents=True);app=base/'app';app.mkdir()
    for p in (ROOT/'app').iterdir():
        if p.suffix in ('.py','.c','.vasp'):shutil.copy2(p,app/p.name)
    shutil.copy2(ROOT/'USAGE.zh-CN.txt',base/'使用说明.txt')
    shutil.copy2(ROOT/'packaging'/platform/'NOTICES.txt',app/'NOTICES.txt')
    runtime=app/'runtime'
    if platform=='win':
        runtime.mkdir()
        with zipfile.ZipFile(download(platform)) as archive:archive.extractall(runtime)
        shutil.copy2(ROOT/'launchers/boot.c',app/'launcher.c')
        for name in ('studio.ico','studio.rc'):shutil.copy2(ROOT/'launchers'/name,app/name)
        run(os.environ.get('WINDRES','x86_64-w64-mingw32-windres'),'studio.rc','-O','coff','studio.o',cwd=app)
        run(os.environ.get('MINGW_CC','x86_64-w64-mingw32-gcc'),'-Os','-s','-static','-municode','-mwindows','-finput-charset=UTF-8','launcher.c','studio.o','-luser32','-o',base/'FDMNES-Studio.exe',cwd=app)
        (app/'studio.o').unlink()
        kernel(app/'quickconv_core.dll',True)
    else:
        with tarfile.open(download(platform)) as archive:archive.extractall(base)
        (base/'python').rename(runtime)
        for name in ['include','share','lib/python3.14/site-packages','lib/python3.14/ensurepip','lib/python3.14/idlelib','lib/python3.14/test']:
            shutil.rmtree(runtime/name,ignore_errors=True)
        for p in (runtime/'bin').iterdir():
            if p.name!='python3.14':p.unlink()
        shutil.copy2(ROOT/'launchers/start.c',app/'launcher.c')
        run(os.environ.get('CC','cc'),'-Os','-s',app/'launcher.c','-o',base/'FDMNES-Studio')
        kernel(app/'quickconv_core.so')
        fonts=app/'fonts';fonts.mkdir()
        from fontTools.ttLib import TTFont
        collection=Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
        font=TTFont(collection,fontNumber=2)
        font.save(fonts/'NotoSansCJKsc-Regular.otf')
        shutil.copy2('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',fonts/'DejaVuSans.ttf')
        shutil.copy2('/usr/share/doc/fonts-noto-cjk/copyright',fonts/'LICENSE-Noto.txt')
        shutil.copy2('/usr/share/doc/fonts-dejavu-core/copyright',fonts/'LICENSE-DejaVu.txt')
        shutil.copy2(ROOT/'packaging/linux/fonts.conf',app/'fonts.conf')
    shutil.copytree(ROOT/'packaging'/platform/'licenses',runtime/'licenses',dirs_exist_ok=True)
    dist=ROOT/'dist';dist.mkdir(exist_ok=True)
    paths=[p for p in sorted(base.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and not p.is_symlink()]
    if platform=='win':
        out=dist/f'FDMNES-Studio-{VERSION}-Windows-x64.zip'
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p in paths:z.write(p,'FDMNES-Studio/'+p.relative_to(base).as_posix())
        with zipfile.ZipFile(out) as z:assert z.testzip() is None
    else:
        out=dist/f'FDMNES-Studio-{VERSION}-Linux-x64.tar.gz'
        with tarfile.open(out,'w:gz',compresslevel=5) as z:
            for p in paths:
                ti=z.gettarinfo(str(p),'FDMNES-Studio/'+p.relative_to(base).as_posix())
                ti.uid=ti.gid=0;ti.uname=ti.gname=''
                with p.open('rb') as f:z.addfile(ti,f)
    print(out.name,out.stat().st_size)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--kernel-only',action='store_true')
    args=parser.parse_args()
    if args.kernel_only:kernel(ROOT/'app/quickconv_core.so')
    else:
        build('win');build('linux')
        files=sorted((ROOT/'dist').glob('FDMNES-Studio-*'))
        (ROOT/'dist/SHA256SUMS.txt').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in files))
