"""Generated near-edge curves only. No installed solver or external data."""
import csv
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from automatic import fit_request,make_plan,QUICK_BOUNDS
from edges import EDGES
from engine import Job,output,LIMITS
from model import defaults,Spectrum
from quickconv import Kernel
from structures import ELEMENTS,structure
from widths import EDGENAMES,WIDTHS,resolve,identity,tabulated

GRID=list(range(-30,86))
CURVE=' = E_edge\nEnergy <xanes>\n'+''.join(
    f'{v} {1+math.exp(-((v-12)/4)**2)}\n' for v in GRID)


def raw(header='7112 26 1 1'):
    return header+' 0 0 0 1 1'+CURVE


def experiment(shift=2):
    p=dict(defaults(raw()),shift=shift,gm=14.,gs=1.5)
    return Spectrum('demo',[7112+v+shift for v in GRID],Kernel(raw()).curve(p),meta=dict(e0=7112+shift))


class Widths(unittest.TestCase):
    def test_coverage_and_header_codes(self):
        self.assertEqual(set(EDGES),set(WIDTHS))
        for symbol,energies in EDGES.items():
            self.assertEqual(len(energies),len(WIDTHS[symbol]))
            for i,energy in enumerate(energies):
                meta=[energy,ELEMENTS.index(symbol),2 if i else 1,i or 1]
                self.assertEqual(identity(meta),(symbol,EDGENAMES[i]))
                value,source=resolve(meta)
                self.assertEqual(source,'table')
                self.assertTrue(LIMITS['gh'][0]<=value<=LIMITS['gh'][1])
        self.assertIsNone(tabulated('Fe','M5'))
        self.assertIsNone(resolve([7112,26,3,3])[0])
        self.assertIsNone(resolve([7112,0,1,1])[0])

    def test_native_precedence_and_raw_fallback(self):
        for header,width in [('7112 26 1 1',1.25),('8979 29 1 1',1.55),('24350 46 1 1',6.24),
                             ('3604 46 2 1',4.93),('3330 46 2 2',2.43),('3173 46 2 3',2.25),
                             ('11564 78 2 3',5.31),('453.8 22 2 3',.22),('80725 79 1 1',52)]:
            for missing in (None,0,float('nan')):
                self.assertEqual(defaults(raw(header),missing)['gh'],width)
            self.assertEqual(defaults(raw(header),1.23)['gh'],1.23)

    def test_disagreeing_edge_and_insufficient_window(self):
        with self.assertRaises(ValueError):fit_request(experiment(),raw('7112 26 2 3'))
        with self.assertRaises(ValueError):fit_request(experiment(),raw(),window=(7112,7122))

    def test_auto_without_log(self):
        a=experiment()
        text='2\nexample\nFe 0 0 0\nO 2 0 0\n'
        plan=make_plan(structure(text),1,[a])
        obj=dict(targets=[a],plan=plan,options=plan['options'],structure=text,name='demo',excluded=[])
        with tempfile.TemporaryDirectory() as d,patch.object(Job,'compute',return_value={'raw':raw(),'gh':None}) as compute,patch.object(Job,'invoke',side_effect=AssertionError):
            job=Job(None,Path(d),'auto',obj);job.run()
            self.assertEqual(job.state['status'],'done',job.state);compute.assert_called_once()
            self.assertEqual(job.result['width_source'],'table')
            fit=job.result['fits'][0]
            self.assertEqual(fit['params']['gh'],1.25)
            self.assertLess(fit['nrmse'],1e-8)
            for key,value in dict(shift=2,gm=14,gs=1.5,ec=30,el=30).items():
                self.assertAlmostEqual(fit['params'][key],value)
            with (Path(d)/'summary.csv').open(encoding='utf-8-sig') as f:
                self.assertEqual(next(csv.DictReader(f))['Gamma_hole_source'],'table')

    def test_bound_hit_never_expands(self):
        req=fit_request(experiment(12),raw())
        self.assertEqual(set(req['bounds']),{'shift','gm','gs'})
        with tempfile.TemporaryDirectory() as d,patch.object(Job,'invoke',side_effect=AssertionError):
            job=Job(None,Path(d),'search',req);job.run()
            self.assertEqual(job.state['status'],'done',job.state)
            self.assertEqual(job.result['calls'],0)
            self.assertIn('shift',job.result['boundary'])
            with (Path(d)/'ranking.csv').open(encoding='utf-8-sig') as f:
                for row in csv.DictReader(f):
                    for k,(lo,hi) in QUICK_BOUNDS.items():self.assertTrue(lo<=float(row[k])<=hi)
                    self.assertEqual(float(row['gh']),1.25)

    def test_absolute_axis_converted_once(self):
        lines=raw().splitlines()
        absolute='\n'.join(lines[:2]+[f"{v+7112} {line.split()[1]}" for v,line in zip(GRID,lines[2:])])
        self.assertEqual(output(absolute,True),output(raw(),True))
