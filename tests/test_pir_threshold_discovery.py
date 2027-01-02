"""Contract tests for the isolated PIR runner; no network or publication."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import pir_telegram_backtest as adapter
import pir_ml_runner as runner

class Model:
    classes_=np.array(['DECLINING','RISING','STABLE'])
    def predict(self,X):return np.array(['DECLINING','RISING','STABLE','DECLINING'])
    def predict_proba(self,X):return np.array([[.9,.05,.05],[.3,.4,.3],[.2,.3,.5],[.45,.3,.25]])

class ConfidenceTests(unittest.TestCase):
    def test_zero_legacy_no_probability_call(self):
        model=Model()
        with patch.object(model,'predict_proba',side_effect=AssertionError):
            self.assertListEqual(adapter.apply_threshold(model,np.arange(4),0).tolist(),model.predict(None).tolist())
    def test_abstain_counts_against_true_class_and_coverage(self):
        actual=np.array(['DECLINING','RISING','STABLE','DECLINING'])
        p=adapter.apply_threshold(Model(),np.arange(4),50)
        self.assertListEqual(p.tolist(),['DECLINING','ABSTAIN','STABLE','ABSTAIN'])
        m=adapter.summary(actual,p)
        self.assertEqual((m['tp'],m['fp'],m['fn']),(1,0,1))
        self.assertEqual(m['class_counts'],{'DECLINING':{'correct':1,'total':2},'STABLE':{'correct':1,'total':1},'RISING':{'correct':0,'total':1}})
        self.assertEqual((m['issued'],m['abstained'],m['coverage']),(2,2,50.0))
        self.assertEqual(m['n'],4)
    def test_100_abstains_without_perfect_probability(self):
        p=adapter.apply_threshold(Model(),np.arange(4),100)
        self.assertTrue(np.all(p=='ABSTAIN'))
        m=adapter.summary(np.array(['DECLINING','RISING','STABLE','DECLINING']),p)
        self.assertEqual((m['tp'],m['fp'],m['fn'],m['macro_f1'],m['coverage']),(0,0,2,0.,0.))
    def test_unsupported_threshold_blocks_before_training(self):
        with tempfile.TemporaryDirectory() as t:
            env={**os.environ,'RUNNER_TEMP':t,'PIR_JOB_ID':'unittest-threshold','PIR_KIND':'train','PIR_MODEL':'v32','PIR_DATASET':'existing','PIR_SOURCE':'auto','PIR_THRESHOLD':'70'}
            subprocess.run([sys.executable,str(ROOT/'scripts/pir_ml_runner.py'),'prepare'],env=env,check=True,capture_output=True)
            data=json.loads(Path(t,'pir-ml-unittest-threshold/result.json').read_text())
            self.assertEqual(data['state'],'blocked');self.assertIsNone(data['threshold'])
    def test_invalid_threshold_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            env={**os.environ,'RUNNER_TEMP':t,'PIR_JOB_ID':'unittest-invalid','PIR_KIND':'train','PIR_MODEL':'v35','PIR_DATASET':'existing','PIR_SOURCE':'telegram-v35','PIR_THRESHOLD':'101'}
            subprocess.run([sys.executable,str(ROOT/'scripts/pir_ml_runner.py'),'prepare'],env=env,check=True,capture_output=True)
            data=json.loads(Path(t,'pir-ml-unittest-invalid/result.json').read_text())
            self.assertEqual(data['state'],'failed');self.assertIsNone(data['threshold'])

class DiscoveryTests(unittest.TestCase):
    def test_configs_cannot_fake_compatible_schema(self):
        x={'dataset_info':{'a':{'features':{'id':{},'published_at':{},'key_skills':{}}},'b':{'features':{'title':{},'city':{},'salary':{}}}}}
        self.assertFalse(any(runner.vacancy_columns(c,'v35') for c in runner.schema_names(x)))
        x={'dataset_info':{'a':{'features':{k:{} for k in ('id','published_at','key_skills','title','city','salary')}}}}
        self.assertTrue(any(runner.vacancy_columns(c,'v35') for c in runner.schema_names(x)))
    def test_preserves_known_training_keys(self):
        for model,name,key in [('v35','Telegram РФ (архив)','telegram-v35'),('v40','Djinni (архив)','djinni-v40'),('v37','npm Downloads','npm-react'),('v38','Stack Exchange API','so-python')]:
            r=runner.source(model,name,'https://example.invalid','status','detail')
            self.assertEqual((r['key'],r['source_key'],r['model']),(key,key,model))
    def test_model_specific_discovery_fails_closed(self):
        # Denied internet does not fabricate candidates or mark training allowed.
        with patch.object(runner,'req_json',side_effect=OSError),patch.object(runner.urllib.request,'urlopen',side_effect=OSError):
            rows=runner.find_sources('v35')
        self.assertTrue(rows)
        self.assertEqual({row['model'] for row in rows},{'v35'})
        self.assertTrue(all('подходит' not in row['status'] for row in rows))
        self.assertEqual(rows[0]['key'],'telegram-v35')

if __name__=='__main__':unittest.main()
