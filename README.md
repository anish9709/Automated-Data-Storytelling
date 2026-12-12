# Automated Data Storytelling: AdventureWorks Sales

Your Excel data -> Python calculates every number -> JSON facts -> AI model writes the story -> automatic number check -> you review and approve -> download.
The AI never calculates. It only explains numbers that Python has already worked out, and every bullet must cite a fact ID like [F3].

## 1. Run it (Windows)
1. Unzip the folder. Double-click **run.bat**.
2. First time only: Notepad opens a file called `.env`. Paste your API key (section 3 or 4), save, close.
3. Wait for the install. The app opens in your browser (http://localhost:8501). The first load reads the 14 MB Excel file and takes about 30 seconds.
4. Click **Generate stories** in the left sidebar.

No key yet? It still runs in **demo mode** (template text, no AI) so you can see the layout.

By hand instead (VS Code terminal, PowerShell):
    python -m pip install -r requirements.txt
    python -m streamlit run app.py

## 2. What you see
The six Power BI pages become six sections, `Dashboard 1` to `Dashboard 6`. Each has KPI tiles, a written story
(summary, trends, anomalies, potential drivers, implications, proposed actions), red warnings for anything the checker
dislikes, data-quality notices, an edit/approve/reject box, and an "Evidence" panel with charts, tables and the exact JSON sent to the AI.
- **Period**: "All time" matches the totals in Power BI. Pick a fiscal quarter, year or month to get comparisons and anomalies.
- **Audience**: Executive (short) or Analyst (detailed). Same facts, different depth.
- **Check box at the top**: compares the app's totals with your Power BI numbers.

## 3. Practice with NVIDIA NIM (free)
1. Go to https://build.nvidia.com and sign in (a free NVIDIA developer account; phone verification may be asked).
2. Open any chat model and click **Get API Key** (or Settings -> API Keys). The key starts with `nvapi-`.
3. In `.env` (Option A is already set up) paste the key after `OPENAI_API_KEY=`.
4. Run `python list_models.py` to see the exact model names your key can use, and paste one into `OPENAI_MODEL`.
   Model names change over time, so this step avoids "model not found" errors.
5. Free access is for trying things out and has rate limits, so use the sample data, not company data.

## 4. Use your company's Gen AI tool
Ask your IT / AI platform team these questions (you need **API access**, a chat window alone is not enough):
1. What is the API endpoint (URL) and the model or deployment name?
2. How do I authenticate (API key, token, Azure login)? Do I need VPN or a proxy?
3. Is it OpenAI-compatible or Azure OpenAI? If not, send me the sample request and response.
4. Is it approved for sales data? Is there a certificate file I must trust?

Then fill in `.env`:
- **OpenAI-compatible** (LiteLLM, internal gateways, vLLM, Ollama...): Option B. Three lines: key, base URL, model.
- **Azure OpenAI**: Option C. `LLM_PROVIDER=azure`, key, endpoint, deployment name.
- **Anything else** (its own JSON format): Option D. Copy the company's sample request into `CUSTOM_LLM_BODY`, replacing the
  system prompt text with `{{SYSTEM}}`, the user text with `{{USER}}`, the model with `{{MODEL}}` and the token with `{{API_KEY}}`.
  Set `CUSTOM_LLM_RESPONSE_PATH` to where the answer text sits in the response, e.g. `result.text` or `choices.0.message.content`.
  Example: a company API that takes `{"prompt": "..."}` and returns `{"output": "..."}` needs
      CUSTOM_LLM_BODY={"prompt": "{{SYSTEM}}\n\n{{USER}}"}
      CUSTOM_LLM_RESPONSE_PATH=output
- **Company certificate errors** (`CERTIFICATE_VERIFY_FAILED`): set `CA_BUNDLE` to the certificate file IT gives you.
  Do not turn certificate checking off.

## 5. If something goes wrong
| Message | Meaning |
|---|---|
| 401 / 403 | Wrong or expired key, or no permission for that model |
| 404 model not found | Wrong model name. Run `python list_models.py` |
| 429 | Rate limit. The app waits and retries; try fewer dashboards at once |
| Connection / timeout | VPN or proxy needed, or wrong base URL |
| Story shows plain text without sections | The model ignored the JSON format. Try a stronger model |
| Red "Review needed" boxes | Working as intended: a number, evidence ID or wording needs a human look |

## 6. Files
- `app.py` the Streamlit screen. `analytics.py` all calculations. `llm.py` prompt, model calls, answer checker.
- `loader.py` joins the 7 Excel sheets into one table. `config.json` dashboards, KPI definitions, thresholds.
- `.env` your settings (never share it). `story_log.json` is created when you approve or reject (versions, reviewer, evidence).

## 7. Definitions and limits (please read)
- Orders = number of sales order lines, exactly as your Power BI card "Total Orders" (121,253). There are 31,455 distinct sales orders.
- Customers, Products, Resellers: Power BI counts all rows of the lookup tables (18,485 / 397 / 701). The app counts those that actually bought
  (18,484 / 350 / 635). The check box at the top explains this.
- The data ends on **15 Jun 2020**, so FY2020 Q4, FY2020 and June 2020 are incomplete. The app warns about it. Quarter-over-quarter
  comparisons against FY2020 Q4 are therefore unreliable. Pick FY2020 Q3 for a clean latest quarter.
- The "MoM%" column in your Time Analysis table could not be reproduced from the raw data without its DAX. YoY% matches exactly.
  The app computes its own change against the previous period at the level you choose.
- Anomaly rule: the period is compared with the average of the previous 4 quarters (2 years / 6 months). A flag means "unusual versus recent history", not "something is wrong".
  Fast growth can look like a spike. Margin is flagged when it moves 3 percentage points. Change the numbers in `config.json`.
- The map on your Geographic page needs an Azure Maps sign-in and is not used.
- Numbers shown have no currency symbol because the file does not say which currency. Set `"currency": "$"` in `config.json` if it is dollars.
- The number checker catches numbers that are not in the data, fake evidence IDs, bullets without evidence and causal wording.
  It cannot catch a real number attached to the wrong thing, so a human review is still needed.
- This version reads an Excel file. A live connection to Power BI (REST API) and scheduled refresh are a next step.
