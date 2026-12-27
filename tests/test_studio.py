"""Independent synthetic fixtures; no personal spectra or native binary required."""
import json, math, tempfile, unittest, zipfile, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from engine import Job, conv_input, output
from model import Spectrum, compare, defaults, load, from_table
from quickconv import Kernel,preview_text
from structures import render,structure

GRID=list(range(-20,101))
RAW='7112 26 1 1 0 0 0 1 1 = E_edge\nEnergy <xanes>\n'+''.join(
    f'{x} {0.2+1/(1+math.exp(-x/3))+0.7*math.exp(-((x-12)/4)**2)+0.3*math.exp(-((x-30)/5)**2)}\n' for x in GRID)

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.k=Kernel(RAW);self.p=defaults(RAW)
        x,y,m=output(RAW,True);self.sim=Spectrum('synthetic raw',[q+m[0] for q in x],y,RAW)

    def test_search_without_fdmnes(self):
        p=dict(self.p,shift=2,gm=12,gs=1)
        exp=Spectrum('synthetic target',[x+2 for x in self.sim.x],self.k.curve(p))
        payload=dict(raw=RAW,exp=dict(name=exp.name,x=exp.x,y=exp.y),params=self.p,
                     bounds=dict(shift=[-4,4],gm=[6,14],gs=[0,2]),window=[7100,7190],rounds=3)
        with tempfile.TemporaryDirectory() as d, patch.object(Job,'invoke',side_effect=AssertionError('unexpected native process')):
            job=Job(None,Path(d),'search',payload);job.run()
            self.assertEqual(job.state['status'],'done',job.state)
            r=job.result;self.assertEqual(r['calls'],0)
            self.assertLess(r['best']['nrmse'],r['initial']['nrmse'])
            self.assertAlmostEqual(r['best']['nrmse'],compare(exp,self.sim,r['local'],r['params'],r['window'])['nrmse'],places=8)
            self.assertLess(r['best']['nrmse'],.15)

    def test_roundtrip_native_and_local(self):
        p=dict(self.p);y=self.k.curve(p)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'test.zip'
            for backend in ['local','native']:
                with zipfile.ZipFile(f,'w') as z:
                    z.writestr('raw.txt',RAW);z.writestr('conv.txt',conv_input(p))
                    z.writestr('result.txt' if backend=='native' else 'preview_local.txt',preview_text(GRID,y))
                    z.writestr('settings.json',json.dumps(dict(params=p,backend=backend,native_calls=int(backend=='native'),comparisonWindow=[7100,7190])))
                item=load(f,'sim');self.assertEqual(item['spectrum'].raw,RAW)
                self.assertEqual(item['window'],(7100,7190))
                self.assertEqual(bool(item['native']),backend=='native')

    def test_convolved_csv_and_units(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'comparison.csv'
            f.write_text('Energy_eV,Theory\n7110,.1\n7111,.2\n7112,.4\n7113,.5\n')
            item=load(f,'sim');s=from_table(item,item['i'],item['j'],item['axis'])
            self.assertIsNone(s.raw);self.assertEqual(s.x[0],7110)
            self.assertEqual(s.meta['energy_column'],1)

    def test_no_unsupported_keyword(self):
        sample=Path(__file__).resolve().parents[1]/'app/Test-Pd.vasp'
        s=structure(sample.read_text())
        inp=render(s,dict(site=1,edge='K',method='Green',radius=3,grid='-15 2 65 5 100'))
        self.assertNotIn('No_Check_Digit',str(inp));self.assertNotIn('Per_atom',str(inp))

if __name__=='__main__':unittest.main()
