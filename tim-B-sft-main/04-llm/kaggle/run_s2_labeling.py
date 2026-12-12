#!/usr/bin/env python3
"""Run S2 labeling on Gemini teachers in parallel."""
import glob
import os
import sys

bundles = sorted(glob.glob('/Users/rpurusa/Downloads/aitf/04-llm/data/bundles/sft-*.zip'))
os.environ['AITF_SFT'] = ','.join(bundles)
os.environ['GT_OUT'] = 'gt-s2'
os.environ['AITF_MODEL'] = 'dummy'

sys.path.insert(0, '/Users/rpurusa/Downloads/aitf/04-llm/kaggle')
import gt_panel

model = sys.argv[1]
workers = int(sys.argv[2]) if len(sys.argv) > 2 else 6

sys.argv = ['gt_panel.py', model, '--screening', 'S2', '--workers', str(workers)]
gt_panel.main()
