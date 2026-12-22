from pathlib import Path
import tempfile,unittest
import stage_libraries as lib

class Staging(unittest.TestCase):
 def test_real_contract_and_conflict(self):
  with tempfile.TemporaryDirectory() as tmp:
   base=Path(tmp);src=base/'src'; dst=base/'dst';dst.mkdir();data=src/'share/kicad';(data/'template').mkdir(parents=True)
   for table,var,kind,sample,n in lib.TABLES:
    d=data/kind;d.mkdir()
    leaves=[sample]+['Fixture%03d%s'%(i,'.kicad_sym' if kind=='symbols' else '.pretty') for i in range(n-1)]
    for leaf in leaves:
     path=d/leaf
     if kind=='symbols':path.touch()
     else:path.mkdir()
    (data/'template'/table).write_text('(\n'+''.join('(lib (uri "\x24{KICAD10_'+var+'}/'+leaf+'"))\n' for leaf in leaves)+')\n',encoding='utf-8')
   self.assertEqual(lib.check_tables(src,True),{'sym-lib-table':223,'fp-lib-table':155})
   self.assertGreater(lib.merge_no_clobber(src,dst),0)
   self.assertEqual(lib.merge_no_clobber(src,dst),0)
   self.assertEqual(lib.check_tables(src),lib.check_tables(dst))
   (dst/'share/kicad/template/sym-lib-table').write_text('KEEP',encoding='utf-8')
   with self.assertRaises(ValueError):lib.merge_no_clobber(src,dst)
   self.assertEqual((dst/'share/kicad/template/sym-lib-table').read_text(),'KEEP')
   (src/'share/kicad/symbols/Device.kicad_sym').unlink()
   with self.assertRaises(ValueError):lib.check_tables(src)
if __name__=='__main__':unittest.main()
