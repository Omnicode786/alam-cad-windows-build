import copy,importlib.util,json,pathlib,sys,tempfile,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('provision',HERE/'provision.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
class OfflinePackTests(unittest.TestCase):
 def setUp(self):self.j=json.loads((HERE/'official-models.json').read_text())
 def test_scope(self):
  self.assertEqual(len(p.select(self.j,['four-layer'])),6)
  self.assertEqual(len(p.select(self.j,['reference'])),7)
  self.assertEqual(sum(x['bytes'] for x in p.select(self.j,['reference','four-layer'])),1740406)
 def test_pin_and_relative_path(self):
  for key,value in [('path','../bad.step'),('upstream_path','file:///not-allowed'),('upstream_commit','0'*40),('bytes',p.MAX_FILE+1),('sha256','f'*63)]:
   j=copy.deepcopy(self.j);j['models'][0][key]=value
   with self.assertRaises(ValueError):p.select(j,['four-layer'])
 def test_duplicate_case(self):
  j=copy.deepcopy(self.j);j['models'].append(j['models'][0].copy());j['models'][-1]['path']=j['models'][-1]['upstream_path']=j['models'][0]['path'].replace('Capacitor','CAPACITOR')
  with self.assertRaises(ValueError):p.select(j,['reference'])
 def test_no_write_if_bad(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/'library'
   with self.assertRaises(ValueError):p.install(root,self.j,['four-layer'],lambda r:b'wrong')
   self.assertFalse(root.exists())
 def test_existing_unchanged(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/'library';root.mkdir();(root/'mine').write_bytes(b'mine')
   with self.assertRaises(ValueError):p.install(root,self.j,['four-layer'],lambda r:self.fail())
   self.assertEqual((root/'mine').read_bytes(),b'mine')
 def test_cm5_isolated(self):
  j=json.loads((HERE/'official-cm5.json').read_text())
  self.assertEqual(len(p.select(j,['cm5'])),28)
  self.assertEqual(sum(r['bytes'] for r in p.select(j,['cm5'])),1542482)
  with self.assertRaises(ValueError):p.select(j,['four-layer','cm5'])
 def test_footprint_pin_counts(self):
  f=self.j['footprint_source']['verified_declarations'];self.assertEqual(sorted(len(x['pad_numbers']) for x in f.values()),[2,2,10,16,16])
  for path,v in f.items(): self.assertTrue(v['declaration'].endswith('/'+path))
if __name__=='__main__':unittest.main()
