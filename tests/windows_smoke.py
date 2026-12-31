"""Packaged Win32 GUI smoke test. Run with the bundled Windows interpreter."""
import math
from pathlib import Path
import sys
import tempfile
import unittest

root=Path(sys.executable).resolve().parent.parent
sys.path.insert(0,str(root))
import desktop
from winui import dialogs
from quickconv import Kernel
from model import defaults


def fail(message,*args):
    raise AssertionError(message)


def smoke():
    app=desktop.App()
    app.w.message=fail
    try:
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'实验谱.csv'
            grid=list(range(-100,151))
            values=[1/(1+math.exp(-x/3)) for x in grid]
            path.write_text('Energy_eV,norm\n'+''.join(f'{24350+x},{y}\n' for x,y in zip(grid,values)),encoding='utf8')
            from winui import u
            assert u.IsWindowVisible(app.pfields['gs'][1].h)
            assert not u.IsWindowVisible(app.pfields['gh'][1].h)
            app.automatic.set(0);app.mode_changed()
            assert u.IsWindowVisible(app.pfields['gh'][1].h)
            app.automatic.set(1);app.mode_changed()
            app.drop(path)
            assert len(app.targets)==1 and abs(app.exp.meta['e0']-24350)<2
            app.read_structure(root/'Test-Pd.vasp')
            assert len(dialogs)==1
            dialog=dialogs[-1]
            assert any(c.kind=='button' and c.get()=='开始自动拟合' and c.enabled for c in dialog.controls.values())
            assert any(c.kind=='label' and '6 Å' in c.get() for c in dialog.controls.values())
            dialog.close()
            app.calc_dialog()
            dialog=dialogs[-1]
            assert any(c.kind=='entry' and c.get()=='6.0' for c in dialog.controls.values())
            assert {'-20','0.5','60'}<={c.get() for c in dialog.controls.values() if c.kind=='entry'}
            dialog.close()
            app.log_dir=Path(d)
            (app.log_dir/'run.log').write_text('synthetic log')
            app.show_log()
            assert any(c.kind=='log' and 'synthetic log' in c.get() for c in dialogs[-1].controls.values())
            dialogs[-1].close()
            raw='24350 46 1 1 0 0 0 1 1 = E_edge\nEnergy <xanes>\n'+''.join(f'{x} {y}\n' for x,y in zip(grid,values))
            assert len(Kernel(raw).curve(defaults(raw)))==len(grid)
            assert defaults(raw)['gh']==6.24
            assert defaults(raw.replace('24350 46 1 1','3173 46 2 3'))['gh']==2.25
            source=Path(d)/'raw.txt';source.write_text(raw)
            app.read_spectrum(source,'sim')
            app.native=app.kernel.result(app.params);app.manual_sig=app.sig();app.refresh()
            x=app.fit['x']
            for mode in ['拟合区','全谱','残差']:
                app.view.set(mode);app.redraw()
                assert app.fit['x']==x and 'NRMSE' in app.score.get()
            app.write_bundle(Path(d)/'check.zip')
            assert desktop.load(Path(d)/'check.zip','sim')['origin'] is None
            print('Packaged Win32 UI, automatic import, site dialog and native convolution DLL passed.')
    finally:
        app.w.close()


if __name__=='__main__':smoke()
