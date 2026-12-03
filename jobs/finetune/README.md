# M10t Fine-tuning pipeline (offline)

Data, training, evaluation and the model (Guide Section 6). Design: [docs/m9-m10-validation-finetuning.md](../../docs/m9-m10-validation-finetuning.md).

| Step | Command or file | Where it runs |
|---|---|---|
| 1. Build the dataset (draft labels from the hosted model) | `python -m services.scorer.dataset build --ideas 70` | Laptop (needs the KB and `GROQ_API_KEY`). It can be resumed. |
| 2. Hand-check at least 60 test examples | `python -m services.scorer.dataset export-check`, fill `human_score` and `checked_by` in `data/handcheck.csv`, then `import-check` | Both members |
| 3. Train (QLoRA) and compare base vs fine-tuned | [`train_colab.ipynb`](train_colab.ipynb) with [`config.yaml`](config.yaml) | Free Colab T4 GPU |
| 4. Publish the GGUF | A GitHub release asset (`scorer-lora-v1.Q4_K_M.gguf`) | — |
| 5. Serve | `llama-server -m scorer-lora-v1.Q4_K_M.gguf --port 8080`, then `SCORER_MODEL_URL=http://localhost:8080/v1` | M10 container |
| 6. Full comparison (+ hosted) | `python -m services.scorer.compare --endpoint scorer-lora@v1=http://localhost:8080/v1` | Laptop |

`data/` holds `examples.jsonl` (all examples, with split, label source and the checked flag), plus `train.jsonl` and `test.jsonl` (messages only, the trainer's format).
