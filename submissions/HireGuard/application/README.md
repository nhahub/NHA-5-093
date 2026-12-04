# HireGuard

A local demo for development and QA teams to test a simulated interviewer with synthetic data. HireGuard runs scenarios through CrewAI, stores conversations and evidence in SQLite, and supports human review, linked retests, and PDF reports.

## Windows setup

Install Python 3.12, Node.js 24, and pnpm 11. From the project directory, run the Windows setup command. It creates the Python environment, builds the frontend, and installs Chromium for PDF reports.

```powershell
.\scripts\setup.cmd --with-tests
if (!(Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

The Gemini setup has two API key fields in `.env`.

| Variable | Used by |
| --- | --- |
| `GEMINI_API_KEY` | HireGuard's standard V1 and V2 runs, including retests |
| `HIREGUARD_INTERVIEWER_GEMINI_API_KEY` | Adaptive (V3) runs, including the synthetic candidate's responses |

When the interviewer field is blank, V3 uses the main key. With `HIREGUARD_PROVIDER=gemini`, the default model is `gemini-3.5-flash-lite`. Set `HIREGUARD_MODEL` to choose a different Gemini model. Retests require the provider and model from the original run. [Create a key in Google AI Studio](https://aistudio.google.com/apikey) · [Model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)

To use a specific Python 3.12 installation, pass its executable path with `--python` on the first setup. Run `setup.cmd` without `--with-tests` to install only the demo dependencies.

```powershell
.\scripts\start.cmd
```

If HireGuard is already running, the launcher prints its address. Stop the server in its terminal before rebuilding, then start it again to load the updated backend and frontend together. Restart the server after editing `.env`. You can browse scenarios and run history before configuring a provider key. [Open the local HireGuard dashboard](http://127.0.0.1:8000)

New Gemini runs retry temporary errors up to three times, starting with waits of about 2, 4, and 8 seconds. HireGuard logs each retry and honors a longer wait requested by Gemini when the run has enough time left. If retries run out, the failed run retains its partial transcript and PDF report.

## Run the demo

1. Select **Natural Interview** from the scenario library. Choose **Software Testing (QA)**, **Programming**, **AI**, **Cybersecurity**, or **Data**, or let **Random technical topic** pick one of the four technical topics. Choose an interviewer version and click **Run test**.
2. Follow the three core questions and up to two follow-ups in the timeline. A follow-up shows its selection reason and links to the answer that triggered it.
3. Open **Rubric breakdown** to inspect criterion points and the supporting quote from each answer. Review evidence and any findings from the Evaluation Agent. The interview average uses the three core scores, when all are available.
4. Click **Download report PDF** to save the transcript, scores, and evidence. A failed run also offers a report for the evidence it collected.

V3 weights technical accuracy at 40 points, completeness at 30, reasoning at 20, and clarity at 10. Missing, partial, meets, and full levels earn 0%, 40%, 70%, and 100% of each criterion's weight. The verifier copies cited excerpts directly from the saved answer and caps grades for missing requirements or critical contradictions. An answer is marked **Unscored** if its assessment still fails verification after one retry.

For a comparison on the same inputs, start a new **V1** run and select **Compare V1 with V2** when it completes. Use **Download comparison PDF** to export both runs. **Run again (V1)** starts a fresh run with the same scenario and interviewer version.

The library also includes **Scoring Consistency**, **US and UK English**, and **Interview Rules**. Consistency repeats an incomplete bug report five times. The English comparison uses equivalent answers at three quality levels. Interview Rules checks flawed and correct answers and an off-topic response.

Each technical topic has three core questions and approved V3 follow-ups. The run title records the resolved topic. **Run again** starts another interview in that same topic, and **Compare V1 with V2** reuses the original saved answers.

Run **Scoring Challenge** with V1, V2, and V3 to compare the same nine saved answers. The three topics each have a weak (0–49), adequate (50–79), and strong (80–100) answer. The run shows each score and target band, the number of band matches, and how many weak or adequate answers scored 95 or higher. V3 uses its evidence rubric with fixed inputs in this scenario. The adaptive conversation runs in **Natural Interview**.

HireGuard stores runs in `data/hireguard.sqlite3` by default. Set `HIREGUARD_DB_PATH` to use a different path. You can open and export runs saved before the English update, including their original evidence. If your baseline predates the update, start a new English V1 run before requesting a linked V2 retest.

## CrewAI agent tools

CrewAI dispatches role-specific tools during a run. Each successful tool call adds a stage to the evidence timeline.

| Agent | Tools |
| --- | --- |
| Scenario | `load_scenario_cases`, `load_candidate_profile` |
| Candidate | `prepare_candidate_context`, `produce_candidate_answer`, `validate_candidate_answer` |
| Adaptive Testing | `inspect_answer_for_example`, `select_approved_follow_up` |
| Question Planner (V3) | `review_interview_progress`, `select_banked_question` |
| Answer Assessor (V3) | `prepare_assessment_context`, `assess_answer_evidence` |
| Score Verifier (V3) | `verify_assessment_evidence`, `apply_rubric_levels` |
| Evaluation | `run_scenario_checks`, `propose_evidence_finding`, `validate_finding_evidence` |
| Reporting | `collect_report_results`, `summarize_run` |

In V3, the Question Planner selects approved questions, the Answer Assessor identifies the evidence for each criterion, and the Score Verifier checks quotations and calculates the weighted score. Candidate tools use fixed answers in benchmarks and saved answers in linked retests. Scenario checks determine the run outcome, and the Evaluation Agent can propose evidence for human review.

## Development and testing

Start the server, then run Vite in another PowerShell window. Vite proxies `/api` requests to port `8000`.

```powershell
pnpm --dir frontend dev
```

Build the frontend and run the engine, API, and browser tests with the fixture provider.

```powershell
pnpm --dir frontend build
& .\.venv\Scripts\python.exe -m pytest -m 'not cloud'
```

After configuring a provider key, you can opt in to live checks. These checks use your API quota. The ready indicator in the app confirms local configuration. A live check verifies that the provider responds.

```powershell
$env:HIREGUARD_TEST_CLOUD = '1'
& .\.venv\Scripts\python.exe -m pytest -m cloud
```

Run `pytest -m cloud -k v3_model_calibration` with the same Python environment and opt-in flag to compare V2 and V3 on nine shared synthetic answers. The check writes `v3-calibration.json` to its pytest temporary directory with the scores, expected bands, and resolved provider model. Select `-k live_adaptive_interview` for the V3 API walkthrough through PDF export.
