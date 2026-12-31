import ast
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'art' / 'spells'
spec = importlib.util.spec_from_file_location('spell_ledger', SOURCE/'ledger.py')
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


class SpellAtlas(unittest.TestCase):
    def test_coverage(self):
        works = list(ledger.read_score())
        candidates = [k for w in works for k in w['candidateSkillIds']]
        self.assertEqual(608, len(works))
        self.assertEqual(1188, len(set(candidates)))
        self.assertFalse(any(k.startswith('empty_action_spell') for k in candidates))
        self.assertEqual(len(works), len({(w['motion'],w['gesture'],w['ink']) for w in works}))
        for key in ('fireball','arc','ice_nova','vaal_fireball'):
            self.assertIn(key,candidates)
        for w in works:
            self.assertEqual('待验收',w['status'])
            self.assertFalse(w['relatedEffectIds'])
            self.assertEqual(w['markers'],sorted(w['markers']))
            self.assertLess(w['markers'][-1][0],w['frames'][-1])
            self.assertEqual('MIT',w['license'])

    def test_modules(self):
        trees = {p.stem:ast.parse(p.read_text('utf-8')) for p in SOURCE.glob('*.py')}
        def vocabulary(module,name):
            return next(ast.literal_eval(n.value) for n in trees[module].body
                        if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)==name)
        inks = vocabulary('loom','INKS')
        signs = vocabulary('sigils','SIGNS')
        for w in ledger.read_score():
            module,method=w['generator'].split('.')
            self.assertIn(method,[n.name for n in trees[module].body if isinstance(n,ast.FunctionDef)])
            self.assertIn(w['ink'],inks)
            if module=='sigils' or method in ('brand','banner','offering'):
                self.assertIn(w['gesture'].split('-')[0],signs)

    def test_bad_bindings(self):
        line = (SOURCE/'score.tsv').read_text('utf-8').splitlines()[1]
        with TemporaryDirectory() as tmp:
            t=Path(tmp)/'broken.tsv'
            t.write_text(line+'\n'+'x9999'+line[5:],'utf-8')
            with self.assertRaises(ValueError):
                list(ledger.read_score(t))


if __name__ == '__main__':
    unittest.main()
