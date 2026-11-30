# AI-based analysis of NIS2 applicability across EU member states

Code and data for the master's thesis *AI-Based Analysis of Regulatory Requirements Across EU Member States* (Faculty of Informatics, Masaryk University).

The experiment asks local language models whether an organisation falls under the NIS2 Directive as transposed in Belgium, Ireland, the Czech Republic, Hungary and Denmark, how it is classified, and what registration duties apply. Each model answers from a fixed corpus of evidence cards, either with all of a country's cards in the prompt or with the top cards chosen by BM25 retrieval. Answers are then scored by hand.

## Quick start: ask a question

1. Get the code: `git clone <repository URL>` and open the folder, or download it as a ZIP from the repository page and unpack it.
2. Install **Python 3.11 or newer** (https://www.python.org/downloads/; on Windows, tick "Add python.exe to PATH") and **Ollama** (https://ollama.com).
3. Download a model in a terminal: `ollama pull qwen2.5:7b` (about 5 GB). To compare models, also `ollama pull llama3.1:8b` and `ollama pull mistral:latest`.
4. Start the page: on Windows double-click `start-assistant.cmd`; on macOS or Linux run `sh start-assistant.sh`. The first start sets up Python, which takes about a minute. The page opens at http://127.0.0.1:8000 and tells you if Ollama is not running or a model is missing.

A computer with at least 8 GB of RAM is recommended; one answer takes from a few seconds to about a minute.

## Folder layout

| Path | Contents |
|---|---|
| `data/final-dataset.json` | 51 questions with reference answers (30 test, 21 development) |
| `data/final-corpus.json` | 46 evidence cards (EU and the five countries), used by both conditions |
| `data/evidence/` | Card files from which the corpus was combined |
| `data/errata-20261129.txt` | Correction to one reference answer applied during scoring |
| `eval/run_eval.py` | Runs the models through Ollama and saves every answer |
| `eval/retrieval.py` | BM25 lexical retrieval (k1 = 1.5, b = 0.75) |
| `eval/common.py` | Prompt, validation and file handling shared by the scripts |
| `eval/check_inputs.py` | Checks the dataset and cards before a run; combines card files into a corpus |
| `eval/analyze.py` | Exports a review sheet and summarises the human scores into tables |
| `eval/ask.py` | Answers a single question from the command line |
| `eval/app.py` | Local web page for asking questions (the prototype for users): server and answer formatting |
| `eval/web/` | The page itself: `index.html`, `style.css` and `script.js` |
| `eval/tests/` | Unit tests |
| `results/` | The six final runs (`20261130…`, one per model and evidence condition): configuration, inputs, answers and code snapshot |
| `reviews/` | Review sheets; `final-review-scored-20261130.csv` holds the final scores |
| `analysis/final-scored-v3/` | Final result tables (`tables.md`, `tables.tex`, CSV files) |
| `run-final.ps1` | Runs the experiment steps (Windows PowerShell) |
| `start-assistant.cmd`, `start-assistant.sh` | Start the web page on Windows, or on macOS and Linux |
| `archive/` | Earlier pilot and development runs (September–November 2026), their data and review sheets, the first final runs of 24 November 2026 with their scores and tables (see `data/errata-20261129.txt`). Kept locally, not in the repository; not needed to reproduce the final results |

## Requirements

- Python 3.11 and the package in `requirements.txt` (`pip install -r requirements.txt`)
- [Ollama](https://ollama.com) running locally with the models `mistral:latest`, `llama3.1:8b` and `qwen2.5:7b`

## Reproducing the experiment

Run from this folder with Ollama started:

```powershell
powershell -ExecutionPolicy Bypass -File .\run-final.ps1 -Step pull     # first time only: downloads the three models (about 9 GB)
powershell -ExecutionPolicy Bypass -File .\run-final.ps1 -Step check    # unit tests and input checks
powershell -ExecutionPolicy Bypass -File .\run-final.ps1 -Step final -RepeatIds BE-T2,IE-T1,CZ-T2,HU-T3,DK-X3,BE-T1
powershell -ExecutionPolicy Bypass -File .\run-final.ps1 -Step export   # review sheet and unscored tables
```

The final run produces 252 answers: 30 test questions × 3 models × 2 evidence conditions, plus two extra repeats of six questions chosen before the run. Settings: temperature 0, seed 42, context 8,192 tokens, at most 768 output tokens. Existing results are never overwritten.

To build the scored tables from a review sheet:

```powershell
.\.venv\Scripts\python.exe .\eval\analyze.py summarize --runs <the six final run folders> --reviews .\reviews\final-review-scored-20261130.csv --out .\analysis\<new folder>
```

## Asking a question

**Web page.** Start it as in the Quick start above. The browser opens http://127.0.0.1:8000. Describe the organisation (or pick an example), choose a country, a model or **Compare all three**, and the evidence condition, then press Check applicability. The result starts with a short verdict for each model (covered, classification, registration, unsupported citations, time). The short verdict is a second call in which the same model condenses its own answer; the full answer itself is produced exactly as in the evaluation. The full answers and the evidence cards (cited cards first, with links to the sources) open with a click. It runs only on your own computer. Stop it by closing its window (or Ctrl+C).

**Command line.** `eval/ask.py` answers one question with the same prompt, evidence cards and model settings as the final experiment. By default it uses `qwen2.5:7b`, the most accurate model in the evaluation, with all of the country's cards in the prompt.

```powershell
.\.venv\Scripts\python.exe .\eval\ask.py "We are a managed service provider with 60 employees. Are we covered and how are we classified?" --country Hungary
```

Options: `--mode retrieval` (top 3 cards by BM25), `--model` (any installed Ollama model), `--date YYYY-MM-DD` (assessment date). The script prints the evidence given to the model, the answer, the evidence IDs it cites, and a warning for any cited ID that was not in the evidence.

## Scoring

Each answer is labelled `ok`, `partly_ok`, `wrong`, `unscorable` or `not_applicable` for overall correctness, scope, classification, obligations, citation support and handling of uncertainty, and gets a short decision label used to check consistency across repeats. A dimension the question does not ask about is `not_applicable` unless the answer makes a claim about it.
