"""Offline product-only validation; no GitHub output and no CloseLoop registration."""
from hashlib import sha1, sha256
from pathlib import Path
from importlib import util
import argparse
import json
import sys
import unittest

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('source_root',type=Path)
p.add_argument('--model-blob',required=True)
o=p.parse_args()
f=(o.source_root/'todo/model.py').resolve()
raw=f.read_bytes()
actual=sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
if actual!=o.model_blob:
    raise SystemExit('MODEL_SOURCE_BLOB_MISMATCH')
spec=util.spec_from_file_location('model_exact_source', f)
module=util.module_from_spec(spec)
sys.modules[spec.name]=module
spec.loader.exec_module(module)
n=module.normalize_title
c=module.normalize_completed

class ModelOnly(unittest.TestCase):
    def test_title_accepted(self):
        for x,y in [('  a  ','a'),('文'*200,'文'*200),(' x y ','x y')]:
            with self.subTest(length=len(x)):
                self.assertEqual(n(x),y)
    def test_title_rejected(self):
        for x in ('',' \t  ','x'*201,123,None):
            with self.subTest(value_type=type(x).__name__,length=len(x) if isinstance(x,str) else None):
                with self.assertRaises(ValueError):
                    n(x)
    def test_completed_accepted(self):
        self.assertIs(c(True),True)
        self.assertIs(c(False),False)
    def test_completed_rejected(self):
        for x in (0,1,'true','false',None):
            with self.subTest(value=x):
                with self.assertRaises(ValueError):
                    c(x)

print(json.dumps(dict(kind='model_field_checks',model_git_blob=actual,
                      model_bytes_sha256=sha256(raw).hexdigest())),flush=True)
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ModelOnly))
raise SystemExit(0 if r.wasSuccessful() else 1)
