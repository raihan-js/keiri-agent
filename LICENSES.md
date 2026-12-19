# Licences

| Part | Licence |
|---|---|
| Code in this repository, including `skill/jp-invoice-verifier/` | MIT (`LICENSE`) |
| Data: the synthetic invoices, labels and synthetic registry from [Invoice-Check JP](https://huggingface.co/datasets/raihan-js/invoice-check-jp), used here for evaluation (`data/eval/`) | CC BY 4.0. Fictitious companies; do not use it to imitate real invoices |
| The LoRA extractor adapter from Invoice-Check JP (used by the author to produce the cached extractions in `data/eval/qlora_test.jsonl`) | Inherits the **Qwen Research License (non-commercial use only; research or evaluation)** from Qwen2.5-VL-3B-Instruct. **It is not included in this repository or in the skill.** The cached extractions are the adapter's outputs on synthetic invoices |
| NTA qualified-invoice-issuer registry data | Public Data License 1.0 (公共データ利用規約 第1.0版). Not included or redistributed anywhere here. If you use it with the skill, attribute the source (国税庁適格請求書発行事業者公表サイト), say the data was processed, and do not present the result as made by the government |

The skill contains only code and documents written for this project. It has no model weights, no adapter and no Qwen-derived files.
