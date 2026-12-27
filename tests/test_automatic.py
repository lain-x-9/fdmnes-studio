"""Synthetic absorption steps exercise the pipeline without an installed FDMNES."""
import csv
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from automatic import edge_position, make_plan, match_edge, read_experiments
from engine import Job
from model import load
from structures import structure, render, neighborhood

OFFSETS=list(range(-155,191))
STEP=[1/(1+math.exp(-v/2.5)) for v in OFFSETS]
RAW='7112 26 1 1 0 0 -1 1 1 = E_edge\nEnergy <xanes>\n'+''.join(
    f'{x} {y}\n' for x,y in zip(OFFSETS,STEP))
XYZ='2\nexample\nO 0 0 0\nFe 1.92 0 0\n'


class Automatic(unittest.TestCase):
    def table(self,header,rows):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'scan.csv'
            with p.open('w',newline='') as f:
                writer=csv.writer(f)
                if header:writer.writerow(header)
                writer.writerows(rows)
            return read_experiments(load(p,'exp'))[0][0]

    def test_norm_priority_keV_and_raw(self):
        a=self.table(['Energy (keV)','mu','norm','flat'],
                     [((7112+x)/1000,99,y,2*y) for x,y in zip(OFFSETS,STEP)])
        self.assertEqual(a.y,STEP)
        self.assertEqual(a.meta['intensity_column'],3)
        self.assertAlmostEqual(a.meta['e0'],7112,delta=1)
        raw=self.table([],[(7112+x,1+x*.001+2*y) for x,y in zip(OFFSETS,STEP)])
        self.assertEqual(raw.meta['normalization'],'linear')
        self.assertAlmostEqual(raw.y[-1],1,delta=.002)
        norm=self.table([],[(7112+x,y) for x,y in zip(OFFSETS,STEP)])
        self.assertEqual(norm.y,STEP)

    def test_transmission(self):
        a=self.table(['Energy','I0','It'],[(7112+x,10,10*math.exp(-1-y)) for x,y in zip(OFFSETS,STEP)])
        self.assertEqual(a.meta['signal'],'ln(I0/It)')
        self.assertAlmostEqual(a.y[-1],1,delta=.002)

    def test_ambiguity_and_glitch(self):
        with self.assertRaises(ValueError):
            self.table(['energy','norm','normalized'],[(7112+x,y,2*y) for x,y in zip(OFFSETS,STEP)])
        with self.assertRaises(ValueError):edge_position(OFFSETS,[int(x==10) for x in OFFSETS])
        with self.assertRaises(ValueError):self.table([],[(x,y) for x,y in zip(OFFSETS,STEP)])
        with self.assertRaises(ValueError):self.table(['Energy','I0'],[(7112+x,y) for x,y in zip(OFFSETS,STEP)])

    def test_elements(self):
        for symbol,e0,edge in [('Pd',24350.2,'K'),('Cu',8979,'K'),('Fe',7113,'K'),('Pt',11565,'L3'),('Ti',4967,'K')]:
            self.assertEqual(match_edge(symbol,e0),edge)
        self.assertIsNone(match_edge('Ti',24350))
        self.assertIsNone(match_edge('Ti',456.9))

    def test_project_shift_once(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'sample.prj'
            p.write_text('# Athena project file\n'+''.join(
                "[record]"+str(i)+"\n@args = ('label','g"+str(i)+"','bkg_eshift','-20','bkg_e0','7112');\n"
                +"@x = ("+','.join(str(7132+v) for v in OFFSETS)+");\n"
                +"@y = ("+','.join('4' for v in OFFSETS)+");\n"
                +"@norm = ("+','.join(map(str,STEP))+");\n" for i in range(2)))
            targets,sk=read_experiments(load(p,'exp'))
        self.assertEqual(sk,[]);self.assertEqual(len(targets),2)
        self.assertEqual(targets[0].x[155],7112)
        self.assertEqual(targets[0].y,STEP)

    def test_default_radius_and_manual_override(self):
        target=self.table(['energy','norm'],[(7112+x,y) for x,y in zip(OFFSETS,STEP)])
        model=structure('2\nexample\nFe 0 0 0\nO 5 0 0\n')
        options=make_plan(model,1,[target])['options']
        self.assertEqual(options['radius'],6.0)
        self.assertIn('\nRadius\n6.0\n',render(model,options)['input'])
        self.assertEqual(neighborhood(model,1),neighborhood(model,1,6))
        self.assertNotEqual(neighborhood(model,1),neighborhood(model,1,3))
        self.assertIn('\nRadius\n3.0\n',render(model,dict(options,radius=3))['input'])

    def test_one_structure_two_fits(self):
        targets=[self.table(['energy','norm'],[(7112+x+shift,y) for x,y in zip(OFFSETS,STEP)]) for shift in (0,2)]
        model=structure(XYZ)
        with self.assertRaises(ValueError):make_plan(model,1,targets)
        plan=make_plan(model,2,targets)
        self.assertEqual(plan['options']['site'],2)
        args=dict(targets=targets,plan=plan,options=plan['options'],structure=XYZ,name='test',excluded=[])
        with tempfile.TemporaryDirectory() as d,patch.object(Job,'compute',return_value={'raw':RAW,'gh':1.2}) as compute,patch.object(Job,'invoke',side_effect=AssertionError('unexpected subprocess')):
            job=Job(None,Path(d),'auto',args);job.run()
            self.assertEqual(job.state['status'],'done',job.state);compute.assert_called_once()
            self.assertEqual(len(job.result['fits']),2)
            self.assertTrue((Path(d)/'summary.csv').exists())
            for row in job.result['fits']:
                self.assertLessEqual(row['nrmse'],row['initial'])
                self.assertEqual(row['params']['gh'],1.2)
                self.assertEqual(row['params']['cut'],-1)
                self.assertTrue((Path(d)/row['folder']/'comparison_local.csv').exists())

    def test_cancel_before_compute(self):
        with tempfile.TemporaryDirectory() as d,patch.object(Job,'compute') as compute:
            job=Job(None,Path(d),'auto',dict(targets=[],plan=dict(options={},symbol='Fe'),excluded=[]))
            job.abort.set();job.run();compute.assert_not_called()
            self.assertEqual(job.state['status'],'stopped')


if __name__=='__main__':unittest.main()
