"""LoRA SFT Qwen2.5-3B-Instruct dari data/sft-train/{train,val}.jsonl (Kaggle T4 x2 / P100).

Loss hanya di jawaban assistant. Output adapter: /kaggle/working/qwen-aitf-lora
Jalankan di Kaggle: !pip -q install trl peft  lalu  !python train_qwen_lora.py
"""
import glob
import json
import os

import torch
from datasets import Dataset
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer

MODEL = os.environ.get('AITF_BASE', 'Qwen/Qwen2.5-3B-Instruct')
DATA = os.environ.get('AITF_SFT_DATA') or os.path.dirname(
    (glob.glob('/kaggle/input/**/train.jsonl', recursive=True) or ['../data/sft-train/train.jsonl'])[0])
OUT = os.environ.get('AITF_LORA_OUT', '/kaggle/working/qwen-aitf-lora')


def load(name):
    rows = [json.loads(l) for l in open(os.path.join(DATA, f'{name}.jsonl'), encoding='utf-8')]
    # prompt-completion: TRL hanya menghitung loss di completion (jawaban JSON)
    return Dataset.from_list([{'prompt': r['messages'][:2], 'completion': r['messages'][2:]} for r in rows])


train, val = load('train'), load('val')
print('train', len(train), 'val', len(val), 'data', DATA)

cfg = SFTConfig(
    output_dir=OUT, num_train_epochs=3, per_device_train_batch_size=1, gradient_accumulation_steps=8,
    learning_rate=1e-4, lr_scheduler_type='cosine', warmup_ratio=0.05, logging_steps=5,
    eval_strategy='epoch', save_strategy='epoch', save_total_limit=1, load_best_model_at_end=True,
    max_length=8192, gradient_checkpointing=True,
    fp16=True, bf16=False, report_to='none',
    model_init_kwargs={'torch_dtype': torch.float16},
)
lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type='CAUSAL_LM',
                  target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'])
trainer = SFTTrainer(model=MODEL, args=cfg, train_dataset=train, eval_dataset=val, peft_config=lora)
trainer.train()
trainer.save_model(OUT)
print('adapter:', OUT, trainer.evaluate())
