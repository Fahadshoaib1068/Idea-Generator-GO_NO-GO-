# 0009: Scoring chain (features → model → rules) and the fine-tuned scorer

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-12-02
- **Builds on:** ADR 0003 (deterministic verdict engine), ADR 0005 (orchestrator, parallel scorers) and ADR 0008 (model calls through M5).

## Context

M9 needs four scorers, each with its own rubric, tools and output schema. Each must combine computed features with model judgment, and cite evidence ids or abstain.

M10 must be a fine-tuned 1–3B model (LoRA/QLoRA) in its own container. It needs 300+ training examples, at least 60 of them hand-checked, a hosted fallback, and a comparison of the base, fine-tuned and hosted models.

The laptop has no GPU and little disk space. Training must happen on free Colab or Kaggle GPUs.

## Options

- **Model judgment:**
  1. The model scores freely.
  2. The model scores with the computed features in its prompt, under a versioned rubric, and must cite evidence it was shown.
- **When the model fails:**
  1. Fail the run.
  2. Fall back to the hosted model.
  3. Fall back to the hosted model, then to deterministic rubric rules.
- **Base model:**
  1. Llama-3.2-1B
  2. Qwen2.5-1.5B-Instruct
  3. Phi-3.5-mini (3.8B, over the size limit)
- **Serving:**
  1. Transformers on CPU
  2. llama.cpp with a GGUF file
  3. Ollama

## Decision

- **Chain:**
  - M9 computes the features in code (evidence, products, effort against hours, skills, risk terms).
  - M10 asks the fine-tuned model with features, rubric anchors and evidence. The answer must parse and cite shown ids, retried once.
  - Then M10 asks the hosted model (Groq through M5), with the fallback recorded.
  - If that also fails, M9 scores with the **rubric rules** (`rules@v1`).
  - No evidence means abstain. The path used is reported per dimension.
- **One prompt format** (`services/scorer/prompting.py`), shared by the training data and inference.
- **Base model:** Qwen2.5-1.5B-Instruct (good at JSON, small).
  - QLoRA: rank 16, learning rate 2e-4, 3 epochs, effective batch 16 (`jobs/finetune/config.yaml`).
  - Unsloth on a free Colab T4.
  - Merged and quantised to Q4_K_M GGUF (about 1 GB). The GGUF is published as a release asset, not committed.
- **Serving:** llama.cpp `llama-server` (an OpenAI-compatible API, CPU-friendly, its own container).
- **Labels:** drafted by the hosted model under the same rubrics. A citation of an unshown id drops that example. The data is split by idea (80/20). Only people mark examples as checked (CSV round trip).

## Why

- Features in the prompt anchor the model to numbers computed in code, and the rule fallback keeps every run decidable.
- Evidence checks keep citations honest on every path.
- A 1.5B Q4 model answers on a CPU in seconds, costs nothing per call, and runs without internet. That is the goal of Guide 6: cheaper, faster and more consistent, not smarter.

## Cost

- The training and the base vs fine-tuned evaluation must run on Colab (manual steps, about 30 min).
- Until at least 60 test examples are hand-checked, every comparison is against **draft** labels written by the hosted model, which flatters the hosted model.
- Model calls make Validate slower, so `AGENT_TIMEOUT_SECONDS` must be raised (to about 120).

## AI use

Drafted by AI (Claude Code). The draft labels are AI-generated. The hand checks and this record must be reviewed by both members.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
