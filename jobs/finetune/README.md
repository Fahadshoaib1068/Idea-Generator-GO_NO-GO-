# M10t Fine-tuning pipeline (offline)

The pipeline covers data, training, evaluation and the model (Guide Section 6).

1. Build at least 300 `(idea, evidence, dimension)` examples covering all six dimensions and all score levels.
2. Draft labels with a hosted model, then check at least 60 by hand and mark them. The checked ones are the test set.
3. Split by idea, not by row (80 / 20). Never train on the verdict-tuning labelled set (`eval/verdict`).
4. LoRA / QLoRA on a 1B to 3B open model, on a free GPU (Colab or Kaggle). Record rank, learning rate, epochs and batch size here.
5. Merge the adapter and optionally quantise it (GGUF). Publish the weights as a release asset or to a registry, **never to Git**.

The data, scripts and documented commands will live in this folder. Status: Phase 1 placeholder.
