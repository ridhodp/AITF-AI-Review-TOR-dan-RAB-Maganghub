from __future__ import annotations

from .config import LLMConfig


class QwenModel:
    def __init__(self, config: LLMConfig):
        self.config = config
        self._tokenizer = None
        self._model = None
        self._loaded = False

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> str:
        try:
            import torch
            from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
            from notebook_v2.core import complete_prefilled_json  # noqa: F401 — verify importable

            self._tokenizer = AutoTokenizer.from_pretrained(self.config.model_name)
            kwargs: dict = {"device_map": "auto"}
            if torch.cuda.is_available() and self.config.load_in_4bit:
                kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4",
                )
                kwargs["torch_dtype"] = torch.float16
            elif torch.cuda.is_available():
                kwargs["torch_dtype"] = torch.float16
            else:
                kwargs["torch_dtype"] = torch.float32
            self._model = AutoModelForCausalLM.from_pretrained(self.config.model_name, **kwargs)
            self._model.eval()
            self._loaded = True
            return "loaded"
        except Exception as exc:
            return f"{type(exc).__name__}: {exc}"

    def generate(self, system: str, user: str, prefill: str = "{") -> tuple[str, int]:
        if not self._loaded:
            raise RuntimeError("Model not loaded")
        import torch
        from notebook_v2.core import complete_prefilled_json

        rendered = self._tokenizer.apply_chat_template(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            tokenize=False, add_generation_prompt=True,
        ) + prefill
        inp = self._tokenizer([rendered], return_tensors="pt").to(self._model.device)
        try:
            with torch.inference_mode():
                out = self._model.generate(
                    **inp, max_new_tokens=self.config.max_new_tokens,
                    do_sample=self.config.do_sample, pad_token_id=self._tokenizer.eos_token_id,
                )
        finally:
            # An OOM must not poison the following criteria.
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        text = complete_prefilled_json(
            self._tokenizer.decode(out[0][inp.input_ids.shape[1]:], skip_special_tokens=True)
        )
        return text, int(inp.input_ids.shape[1])
