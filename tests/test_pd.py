"""Generated spectra and fictional identifiers only. No external solver or project files."""
import csv
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from automatic import make_plan,read_experiments
from engine import Job,output
from model import Spectrum,compare,load,defaults
from pd_fit import classify,covered,peak,select
from pd_profile import EXTENDED,FWHM,MAIN,digest,joint,matched_targets,positive_affine
from quickconv import Kernel
from structures import render,structure

GRID=list(range(-30,121))
RAW='24350 46 1 1 0 0 0 1 1 = E_edge\nEnergy <xanes>\n'+''.join(
    f'{v} {1+1.2*math.exp(-((v-30)/4)**2)}\n' for v in GRID)
XYZ='2\nsynthetic\nO 2 0 0\nPd 0 0 0\n'


def target():
    kernel=Kernel(RAW)
    params=dict(defaults(RAW),gm=15.,gs=FWHM)
    return Spectrum('generated',[24352+q for q in GRID],
                    [2.5*y+.04 for y in kernel.curve(params)],
                    meta=dict(e0=24352.,verified=True,profile='demo',sample='alpha',
                              column=2,experiment_sha256=digest(b'table')))


class Project(unittest.TestCase):
    def test_import_and_site(self):
        a=target()
        with tempfile.TemporaryDirectory() as wd:
            path=Path(wd)/'E.txt';sub=Path(wd)/'norm.csv'
            data=''.join(f'{q},{v}\n' for q,v in zip(a.x,a.y))
            path.write_text('Energy_eV,norm\n'+data)
            cfg=dict(profile='demo',sha256=digest(path.read_bytes()),samples={'alpha':2},columns={'alpha':2})
            sub.write_text('Energy_eV,norm\n'+data+'\n')
            b=matched_targets(load(sub,'exp'),sub,cfg)[0]
            self.assertEqual((a.x,a.y),(b.x,b.y))
            self.assertEqual(read_experiments(load(sub,'exp'))[0][0].y,a.y)
            path.write_text(path.read_text()+'\n')
            with self.assertRaises(ValueError):matched_targets(load(sub,'exp'),sub,cfg)
        model=structure(XYZ)
        options=make_plan(model,2,[b])['options']
        text=render(model,options)['input']
        self.assertIn('R_self\n6.0',text)
        self.assertIn('Range\n-30 0.5 60 1 120',text)
        self.assertNotIn('SCF',text)
        with self.assertRaises(ValueError):make_plan(structure(XYZ.replace('O ','Pd ')),2,[b])

    def test_energy_and_coverage(self):
        lines=RAW.splitlines()
        absolute='\n'.join(lines[:2]+[f"{v+24350} {s.split()[1]}" for v,s in zip(GRID,lines[2:])])
        self.assertEqual(output(absolute,True),output(RAW,True))
        self.assertTrue(covered(GRID,[-10,90],[-10,10]))
        raw='\n'.join(lines[:2]+lines[24:])
        with tempfile.TemporaryDirectory() as wd:
            job=Job(None,Path(wd),'search',dict(exp=target(),raw=raw,pd_source={}))
            job.run()
            info=json.loads((Path(wd)/'xanes.json').read_text())
            self.assertEqual(info['status'],'insufficient_window')
            self.assertIsNone(info['selected'])
            self.assertFalse((Path(wd)/'ranking.csv').exists())

    def test_gate(self):
        cases=[(.1,4,.2),(1,None,.2),(1,0,0),(3,0,1),(1,-4,.2),(2.5,-3,.01)]
        rows=[dict(nrmse=n,passed=not classify(n,p,h)) for n,p,h in cases]
        self.assertEqual(select(rows),(rows[0],rows[-1]))
        self.assertEqual(select(rows[:-1]),(rows[0],None))
        self.assertIsNone(peak(range(24356,24361),[1,2,3,4,5],1))
        self.assertEqual(peak(range(24356,24361),[1,2,2,2,1],1),24358)
        self.assertIsNone(positive_affine([1,2,3],[4,3,2]))

    def test_local_dual_fit_and_exports(self):
        a=target()
        with tempfile.TemporaryDirectory() as wd,patch.object(Job,'invoke',side_effect=AssertionError):
            folder=Path(wd)
            job=Job(None,folder,'search',dict(exp=a,raw=RAW,pd_source={}))
            job.run()
            self.assertEqual(job.state['status'],'done',job.state)
            sol=job.result;info=sol['pd']
            self.assertEqual(info['status'],'passed')
            self.assertEqual(sol['calls'],0)
            self.assertAlmostEqual(sol['best']['extra_sigma_eV'],1.)
            self.assertAlmostEqual(sol['best']['offset'],.04)
            self.assertAlmostEqual(sol['best']['scale'],2.5)
            self.assertEqual(sol['params']['shift'],2.)
            self.assertEqual(info['selected']['extended_pct'],sol['best']['nrmse'])
            fit=compare(a,Spectrum('test',[24350+q for q in GRID],[]),
                        sol['local'],sol['params'],EXTENDED,True,info['span'])
            self.assertAlmostEqual(fit['nrmse'],sol['best']['nrmse'])
            with (folder/'extended_curves.csv').open(encoding='utf-8-sig') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),len(fit['x']))
            for row,y in zip(rows,fit['theory']):self.assertAlmostEqual(float(row['selected']),y)
            self.assertTrue((folder/'short.svg').is_file())

    def test_pairing(self):
        meta=dict(profile='demo',sample='alpha',column=2,sites=[2],element='Pd',edge='K',
                  experiment_sha256=digest(b'table'),structure_sha256=digest(XYZ.encode()))
        profile=dict(profile='demo',samples={'alpha':2},sha256=meta['experiment_sha256'])
        row=dict(extended_pct=2.,peak_diff_eV=2.,delta_mu=.12,boundary=['shift'])
        x=dict(**meta,kind='xanes',method='project-profile',selected=row,lowest=row)
        s=dict(nvar=4,nind=9.,rank=4,converged=1,main_pct=1.9)
        e=dict(**meta,kind='exafs',main_settings=MAIN,structure=s,shells={'model':dict(main_pct=.2)})
        def assess(**change):return joint(x,dict(e,**change),profile)['joint_screen']
        self.assertTrue(assess())
        self.assertFalse(assess(structure=dict(s,main_pct=2.)))
        self.assertIsNone(assess(structure=None))
        for change in [dict(rank=3),dict(nind=4),dict(converged=0),dict(main_pct=None)]:
            self.assertIsNone(assess(structure=dict(s,**change)))
        for change in [dict(sites=[1]),dict(structure_sha256=digest(b'other')),dict(column=4),dict(edge='L3')]:
            with self.assertRaises(ValueError):assess(**change)
        self.assertIsNone(assess(status='cancelled'))
        x.update(selected=None,lowest=dict(row,peak_diff_eV=None))
        self.assertFalse(assess())
        x.update(status='insufficient_window')
        self.assertIsNone(assess())


if __name__=='__main__':unittest.main()
