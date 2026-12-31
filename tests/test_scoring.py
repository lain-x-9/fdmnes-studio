"""Generated curves only. Exercise a short native grid and a longer experiment."""
import csv
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from automatic import fit_request, quick_window, read_experiments
from engine import Job, output, revision
from model import Spectrum, compare, csv_data, defaults, load
from quickconv import Kernel
from spectra import saved_origin
from structures import structure, render


class ScoreTest(unittest.TestCase):
    def test_shift_window_and_csv(self):
        offsets=range(-20,61)
        raw='7112 26 1 1 0 0 0 1 1 = E_edge\nEnergy <xanes>\n'+''.join(
            f'{x} {1/(1+math.exp(-x/2))+0.2*math.exp(-((x-10)/6)**2)}\n' for x in offsets)
        grid,y,m=output(raw,True)
        sim=Spectrum('example',[7112+x for x in grid],y,raw)
        exp=Spectrum('generated',[7112.2+x for x in range(-40,100)],
                     [1/(1+math.exp(-x/2)) for x in range(-40,100)],meta={'e0':7112.2})
        req=fit_request(exp,raw)
        win=quick_window(exp,grid,m)
        self.assertEqual(win,(7102,7162))
        self.assertEqual(list(win),req['window'])
        init=defaults(raw);curve=Kernel(raw).curve(init)
        self.assertEqual(len(compare(exp,sim,curve,init)['x']),80)
        with tempfile.TemporaryDirectory() as tmp:
            wd=Path(tmp);j=Job(None,wd,'search',req);j.run()
            self.assertEqual(j.state['status'],'done')
            a=j.result
            first=compare(exp,sim,curve,init,win)
            last=compare(exp,sim,a['local'],a['params'],win)
            self.assertEqual(first['x'],last['x'])
            self.assertEqual(len(first['x']),60)
            for fit,key in [(first,'initial'),(last,'best')]:
                self.assertAlmostEqual(fit['nrmse'],a[key]['nrmse'],places=8)
                self.assertAlmostEqual(fit['R'],a[key]['R'],places=8)
            path=wd/'comparison_local.csv'
            rows=list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
            self.assertEqual(len(rows),60)
            self.assertEqual(rows[0]['Points'],'60')
            self.assertEqual(rows[0]['Backend'],'local')
            self.assertAlmostEqual(float(rows[0]['Delta_E_eV']),a['params']['shift'])
            self.assertAlmostEqual(float(rows[0]['NRMSE_pct']),a['best']['nrmse'])
            self.assertEqual(read_experiments(load(path,'exp'))[0][0].x,list(first['x']))
            row=next(csv.DictReader(io.StringIO(csv_data(last,dict(shift=1),'table','','=unsafe','table'))))
            self.assertEqual(row['Gamma_max_eV'],'')
            self.assertTrue(row['Experiment_source'].startswith("'"))

    def test_provenance_matches_exact_input(self):
        text='2\r\nSynthetic\r\nFe 0 0 0\r\nO 2 0 0\r\n'
        opts=dict(site=1,edge='K',method='Green',radius=6,grid='-10 1 12')
        inp=render(structure(text),opts)['input']
        raw='7112 26 1 1 0 0 0 1 1 = E_edge\nEnergy <xanes>\n'+''.join(
            f'{x} 0.1\n' for x in range(-10,13))
        with tempfile.TemporaryDirectory() as tmp:
            wd=Path(tmp)
            self.assertIsNone(revision(wd))
            (wd/'run.log').write_text(' FDMNES program, Revision 1st of May 2024\n')
            (wd/'spectrum.txt').write_bytes(raw.encode())
            with patch.object(Job,'invoke'):
                result=Job(Path('engine'),wd,'run',dict(name='demo.xyz',structure=text,options=opts)).compute()
            self.assertEqual(result['engine_version'],'1st of May 2024')
            self.assertEqual(result['structure_input'],inp)
            for current in [text,text+'\n']:
                with zipfile.ZipFile(wd/'test.zip','w') as z:
                    z.writestr('structure/source.xyz',current)
                    z.writestr('structure/input.txt',inp)
                with zipfile.ZipFile(wd/'test.zip') as z:
                    self.assertEqual(bool(saved_origin(z,dict(structure=result['origin']),raw)),current==text)
                    self.assertIsNone(saved_origin(z,{},raw))
