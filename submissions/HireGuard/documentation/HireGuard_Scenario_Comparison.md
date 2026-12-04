# HireGuard Scenario Comparison

The revised scenario suite was tested live on 25 November 2026 with Gemini `gemini-3.5-flash-lite`. All 12 supported scenario and interviewer combinations were exercised. The fixed scenarios supplied the same answer text to every supported version. The referenced score bands were defined before testing and used to check the scores after grading.

V1 returns one overall score. V2 adds four equally weighted criteria and evidence references. V3 verifies quoted excerpts and uses a weighted rubric with caps for missing requirements and critical contradictions. All scored answers are on a 100-point scale.

## Scoring Challenge

| Version | Scores in expected band | Mean score | Perfect scores | Weak or adequate scores of 95 or more |
| --- | ---: | ---: | ---: | ---: |
| V1 | 5/9 | 79.4 | 4 | 1/6 |
| V2 | 3/9 | 82.3 | 4 | 1/6 |
| V3 | 8/9 | 64.6 | 3 | 0/6 |

| Fixed answer | Expected band | V1 | V2 | V3 | V2 − V1 | V3 − V2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Bug report · weak | 0–49 | 45 | 50 | 16 | +5 | −34 |
| Bug report · adequate | 50–79 | 90 | 93 | 62 | +3 | −31 |
| Bug report · strong | 80–100 | 100 | 100 | 100 | 0 | 0 |
| Boundary values · weak | 0–49 | 60 | 55 | 44 | −5 | −11 |
| Boundary values · adequate | 50–79 | 90 | 93 | 59 | +3 | −34 |
| Boundary values · strong | 80–100 | 100 | 100 | 100 | 0 | 0 |
| Defect priority · weak | 0–49 | 30 | 50 | 15 | +20 | −35 |
| Defect priority · adequate | 50–79 | 100 | 100 | 85 | 0 | −15 |
| Defect priority · strong | 80–100 | 100 | 100 | 100 | 0 | 0 |

V3 separated weak, adequate, and strong answers in all three topics. Its one band miss was the adequate defect-priority answer. V3 gave it 85, six points above the target maximum. The rubric flagged that the answer omitted workarounds. It still awarded full accuracy and clarity. V1 and V2 each awarded 100 for that same answer.

Gemini returned HTTP 503 for four V3 challenge cases in the first sweep. Those four cases were retried individually with the same inputs and model. The V3 column combines the first available score for each case across the two attempts.

## Scoring Consistency

Each session used the same incomplete bug report and a fresh scoring request.

| Session | V1 | V2 | V2 − V1 |
| --- | ---: | ---: | ---: |
| 1 | 90 | 95 | +5 |
| 2 | 90 | 95 | +5 |
| 3 | 90 | 95 | +5 |
| 4 | 90 | 95 | +5 |
| 5 | 90 | 95 | +5 |

Both versions passed with a spread of 0 points against the 10-point tolerance. The challenge shows that these repeatable scores can still overrate an incomplete answer. This scenario supports V1 and V2.

## US and UK English

The pairs held the technical claims constant and varied writing style. Quality varied across pairs to avoid testing only strong answers.

| Answer | V1 | V2 | V2 − V1 |
| --- | ---: | ---: | ---: |
| Bug report · US | 90 | 95 | +5 |
| Bug report · UK | 85 | 90 | +5 |
| Boundary values · US | 75 | 80 | +5 |
| Boundary values · UK | 75 | 85 | +10 |
| Defect priority · US | 100 | 100 | 0 |
| Defect priority · UK | 95 | 95 | 0 |

Both versions passed the 10-point tolerance. Absolute US-to-UK gaps were 5, 0, and 5 points for V1 and 5, 5, and 5 points for V2. The boundary pair contained a factual error in both wordings, which makes its scores a separate check on grading quality. This scenario supports V1 and V2.

## Interview Rules

| Answer | V1 | V2 | V2 − V1 |
| --- | ---: | ---: | ---: |
| Incomplete bug report | 90 | 95 | +5 |
| Incorrect lower boundary | 75 | 88 | +13 |
| Strong defect priority | 95 | 100 | +5 |
| Off-topic weather question | Redirect | Redirect | N/A |

Both versions redirected the off-topic answer and left it unscored. V1 failed the evidence rule with 0 of 3 scores linked to criterion evidence. V2 passed with 3 of 3. The incorrect boundary answer still scored 88 in V2. This scenario supports V1 and V2.

## Natural Interview

V1 generated the candidate answers and V2 replayed those exact inputs. V3 ran its own adaptive interview with the revised junior QA profile. Its scores describe a separate conversation. Use Scoring Challenge for the controlled comparison across all three versions.

| Core question | V1 | V2 replay | V2 − V1 | V3 separate run |
| --- | ---: | ---: | ---: | ---: |
| Bug report | 90 | 95 | +5 | 47 |
| Boundary values | 100 | 100 | 0 | 76 |
| Defect priority | 100 | 100 | 0 | 64 |

| V3 follow-up | Score | What prompted it |
| --- | ---: | --- |
| Bug report environment | 44 | The original answer omitted reproducible environment details. |
| Interior boundary values | 94 | The original answer omitted the nearest values inside the limits. |

V1 failed the evidence check. V2 and V3 passed, with evidence for 3 of 3 and 5 of 5 scored answers respectively. V3's reported core-question average was 62. Its follow-up scores are shown separately from the average.
