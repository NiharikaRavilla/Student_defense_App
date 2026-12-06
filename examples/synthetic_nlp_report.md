# Sentiment analysis under domain shift

## Problem and objectives
This synthetic project compares a TF-IDF logistic regression baseline with a fine-tuned transformer for sentiment classification. The objective is to understand whether improved in-domain performance survives a change of review domain. All numbers and records in this report are fabricated for software testing.

## Methods and design decisions
We use 2,000 synthetic movie reviews and split them 70/15/15 into train, validation, and test sets before fitting the vectorizer. The TF-IDF vocabulary is fit only on training data to avoid leakage. Logistic regression is a cheap, interpretable baseline. A transformer may capture contextual sentiment but requires more compute. Both methods share the same held-out evaluation split. Hyperparameters are selected using validation macro-F1, never test performance.

## Results and evidence
The baseline obtains a synthetic test macro-F1 of 0.78 and the transformer obtains 0.84. On 500 synthetic restaurant reviews, macro-F1 drops to 0.65 and 0.69 respectively. The comparison supports a difference on these test samples, not a claim of universal model superiority. No confidence interval or significance test was calculated. A paired bootstrap would help quantify uncertainty before making a stronger claim.

## Limitations and failure analysis
The dataset is small and fabricated. Restaurant reviews contain vocabulary not represented in the movie training set. Sarcasm and negation produce errors in both models. The test does not isolate whether domain vocabulary, label shift, or annotation differences explain the performance drop. We assume consistent label definitions across domains; that assumption is unverified.

## Transfer and next experiment
A future experiment would hold label definitions constant, inspect confusion matrices by domain, and compare models on a new domain with uncertainty estimates. Real deployment would require representative data, privacy review, and independent validation. Lower inference cost may justify the baseline if latency and operating cost outweigh the small observed F1 difference.
