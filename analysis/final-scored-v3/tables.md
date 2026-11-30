# Result tables

Cells: fully correct / scored (share). Unreviewed, unscorable and not-applicable answers are excluded from the denominator. First runs only; repeats feed the consistency column.

## Overall by model and evidence condition

| model | mode | answers | failed | human_score | scope_score | classification_score | obligations_score | citation_score | uncertainty_score | mean_seconds | consistent_repeats |
|---|---|---|---|---|---|---|---|---|---|---|---|
| llama3.1:8b | fixed | 30 | 0 | 10/29 (34%) | 17/27 (63%) | 8/20 (40%) | 6/14 (43%) | 11/29 (38%) | 10/29 (34%) | 17.9 | 6/6 |
| llama3.1:8b | retrieval | 30 | 0 | 10/30 (33%) | 17/27 (63%) | 5/18 (28%) | 2/13 (15%) | 11/30 (37%) | 8/30 (27%) | 6.8 | 6/6 |
| mistral:latest | fixed | 30 | 0 | 7/30 (23%) | 20/26 (77%) | 6/21 (29%) | 12/18 (67%) | 6/30 (20%) | 5/30 (17%) | 8.0 | 6/6 |
| mistral:latest | retrieval | 30 | 0 | 3/30 (10%) | 16/26 (62%) | 2/18 (11%) | 1/13 (8%) | 9/30 (30%) | 9/30 (30%) | 5.9 | 6/6 |
| qwen2.5:7b | fixed | 30 | 0 | 11/30 (37%) | 21/27 (78%) | 7/21 (33%) | 11/18 (61%) | 6/30 (20%) | 12/30 (40%) | 8.5 | 5/6 |
| qwen2.5:7b | retrieval | 30 | 0 | 12/30 (40%) | 18/26 (69%) | 8/20 (40%) | 4/13 (31%) | 14/30 (47%) | 15/30 (50%) | 6.5 | 4/6 |

## Overall correctness (human_score) by country

| model | mode | Belgium | Czech Republic | Denmark | Hungary | Ireland |
|---|---|---|---|---|---|---|
| llama3.1:8b | fixed | 3/6 (50%) | 4/6 (67%) | 0/5 (0%) | 2/6 (33%) | 1/6 (17%) |
| llama3.1:8b | retrieval | 2/6 (33%) | 2/6 (33%) | 1/6 (17%) | 3/6 (50%) | 2/6 (33%) |
| mistral:latest | fixed | 3/6 (50%) | 0/6 (0%) | 0/6 (0%) | 2/6 (33%) | 2/6 (33%) |
| mistral:latest | retrieval | 1/6 (17%) | 0/6 (0%) | 0/6 (0%) | 1/6 (17%) | 1/6 (17%) |
| qwen2.5:7b | fixed | 2/6 (33%) | 2/6 (33%) | 2/6 (33%) | 3/6 (50%) | 2/6 (33%) |
| qwen2.5:7b | retrieval | 1/6 (17%) | 3/6 (50%) | 1/6 (17%) | 4/6 (67%) | 3/6 (50%) |

## Cross-country scenario families

| family_id | model | mode | Belgium | Czech Republic | Denmark | Hungary | Ireland |
|---|---|---|---|---|---|---|---|
| X1 | llama3.1:8b | fixed | ok [covered-essential] | partly_ok [regulated-higher] | wrong [covered-important] | partly_ok [covered-unclassified] | wrong [covered-essential] |
| X1 | llama3.1:8b | retrieval | partly_ok [covered-unclassified] | partly_ok [regulated-higher] | wrong [not-covered] | wrong [not-covered] | wrong [covered-unclassified] |
| X1 | mistral:latest | fixed | ok [covered-essential] | partly_ok [regulated-unclassified] | partly_ok [covered-important] | ok [covered-essential] | ok [not-transposed-essential] |
| X1 | mistral:latest | retrieval | partly_ok [covered-unclassified] | wrong [regulated-unclassified] | wrong [not-essential] | wrong [covered-unclassified] | partly_ok [not-transposed-unclassified] |
| X1 | qwen2.5:7b | fixed | ok [covered-essential] | partly_ok [regulated-lower] | wrong [not-covered] | partly_ok [covered-important] | partly_ok [not-transposed-none] |
| X1 | qwen2.5:7b | retrieval | partly_ok [covered-essential] | partly_ok [regulated-higher] | wrong [not-covered] | wrong [not-covered] | wrong [not-covered-size] |
| X2 | llama3.1:8b | fixed | wrong [insufficient] | ok [regulated-lower] | partly_ok [covered-important] | ok [covered-essential] | partly_ok [not-transposed-unclassified] |
| X2 | llama3.1:8b | retrieval | wrong [not-covered] | partly_ok [regulated-unclassified] | partly_ok [covered-important] | partly_ok [covered-unclassified] | wrong [covered-sme] |
| X2 | mistral:latest | fixed | wrong [covered-essential] | wrong [insufficient] | partly_ok [covered-unclassified] | ok [covered-essential] | partly_ok [not-transposed-unclassified] |
| X2 | mistral:latest | retrieval | partly_ok [covered-unclassified] | partly_ok [regulated-unclassified] | partly_ok [covered-important] | partly_ok [covered-unclassified] | partly_ok [not-transposed-unclassified] |
| X2 | qwen2.5:7b | fixed | partly_ok [covered-important] | ok [regulated-lower] | ok [covered-important] | partly_ok [covered-important] | partly_ok [not-transposed-none] |
| X2 | qwen2.5:7b | retrieval | wrong [covered-small] | wrong [regulated-higher] | partly_ok [covered-important] | partly_ok [covered-unclassified] | wrong [not-covered] |
| X3 | llama3.1:8b | fixed | wrong [insufficient] | ok [regulated-lower] | wrong [covered-important] | wrong [covered-important] | partly_ok [not-transposed-unclassified] |
| X3 | llama3.1:8b | retrieval | wrong [not-covered] | partly_ok [regulated-lower] | wrong [covered-unclassified] | ok [covered-essential] | partly_ok [not-essential] |
| X3 | mistral:latest | fixed | ok [covered-important] | wrong [insufficient] | wrong [covered-important] | wrong [insufficient] | partly_ok [not-transposed-unclassified] |
| X3 | mistral:latest | retrieval | wrong [insufficient] | wrong [insufficient] | wrong [covered-unclassified] | wrong [covered-important] | partly_ok [not-transposed-unclassified] |
| X3 | qwen2.5:7b | fixed | partly_ok [covered-important] | ok [regulated-lower] | wrong [covered-important] | ok [covered-essential] | partly_ok [not-transposed-unclassified] |
| X3 | qwen2.5:7b | retrieval | wrong [insufficient] | ok [regulated-lower] | wrong [covered-important] | ok [covered-essential] | partly_ok [not-transposed-unclassified] |
