# Synthetic project: contrastive editing and social bias

## Research problem
Our project addresses social bias in a synthetic language model while preserving its ability to generate fluent text. All datasets and numbers in this report are fabricated for software testing.

## Proposed method and contribution
We propose Contrastive Token Editing to reduce social bias in language models. Our algorithm updates selected parameters using a contrastive objective. We compare Contrastive Token Editing against Gradient Ascent using a shared held-out split. Our contribution is a controlled comparison of these two editing approaches.

## Design and experimental setup
We use a shared evaluation split to avoid comparing models on different prompts. We train on 400 synthetic prompts and evaluate on 100 held-out prompts. We measure bias rate and perplexity to examine bias reduction alongside language-model utility.

## Findings
The synthetic bias rate decreases from 0.30 to 0.20, while perplexity rises from 12 to 14. This result supports a trade-off on these test samples rather than universal superiority. No confidence interval was calculated.

## Limitations
Our evaluation excludes multilingual prompts. This limitation prevents a conclusion about multilingual generalization. We did not perform a deployment study.
