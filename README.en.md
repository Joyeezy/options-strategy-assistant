# Options Strategy Assistant

[中文版](README.md)

A local options strategy assistant for education, strategy screening, and risk communication. It is not a brokerage order-placement tool. It organizes common options strategies into a unified library and helps users understand, in a trading-desk-like way, how `direction / volatility / time value / risk tolerance / position base` relate to each other.

![Options Strategy Assistant home page](assets/homepage-trader-warm.png)

## ETF option two-day change verification cards (new: command line, offline)

Feed in per-contract CSV files for two trading days. The tool recomputes the volume PCR and open-interest PCR (put/call ratios) and explains how much of the change in sample implied volatility (IV) comes from same-expiry sample changes versus volume-weight drift. When contracts are missing, the roster is incomplete, or quotes cannot be compared, it labels the reason instead of silently filling zeros. This first version ships **fictional input** for the nine Shanghai/Shenzhen ETF option underlyings, distributes no real market data, and does not modify the original strategy screener.

```sh
python3 scripts/etf_two_day.py examples/two_day/previous.csv examples/two_day/current.csv --roster examples/two_day/roster.json --sample
```

[Input fields, validation boundaries, and examples](examples/two_day/README.md) · [View the nine synthetic example cards](examples/two_day/cards.md)

## Why this project works as an open-source showcase

- Runs without a private API, a brokerage account, or real-time market data.
- The repository contains no original e-books or original spreadsheets; public content keeps only structured strategy metadata and generation scripts.
- Clear boundaries: for education and research only, no investment advice, no automatic order placement.
- Lightweight stack: clone it and run or review the code locally.

## Current version highlights

- A ready-to-run `Streamlit` interface with a trader-style home page built for demos.
- Core screening is not "search by strategy name" but by:
  - `Direction`: bullish, bearish, range-bound, two-way volatility, hedging, arbitrage
  - `Volatility view`: volatility up, volatility down, volatility neutral, high volatility, pricing dislocation
  - `Time value`: buy time, sell time, time neutral
  - `Risk level`: low, medium, high
  - `Position base`: no position required, must hold spot, must short spot, institutional/arbitrage account
- Each strategy card highlights:
  - Purpose and structural positioning
  - Maximum profit / maximum loss
  - Break-even point
  - Margin or capital characteristics
  - Greek characteristics and a one-line risk reminder
- A public strategy catalog, `data/strategy_catalog.json`, so the demo runs without the original workbook.

## Project structure

- `app.py`: Streamlit entry point
- `src/options_strategy_assistant/catalog.py`: strategy library loading, screening, and display tables
- `src/options_strategy_assistant/builder.py`: builds the public strategy catalog from a local workbook
- `scripts/build_strategy_catalog.py`: catalog generation script entry point
- `scripts/etf_two_day.py`: offline two-day ETF option verification cards (zero third-party dependencies)
- `examples/two_day/`: fictional sample input, roster, and nine synthetic example cards for the nine ETF option underlyings
- `data/strategy_catalog.json`: publicly distributable seed strategy library
- `assets/homepage-trader-warm.png`: current home page screenshot
- `tests/`: basic unit tests

## Run locally

```bash
git clone https://github.com/Joyeezy/options-strategy-assistant.git
cd options-strategy-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
streamlit run app.py
```

On macOS, you can also double-click the bundled `start_options_strategy_assistant.command`.

## Regenerate the strategy catalog

If you have your own strategy spreadsheet locally, regenerate the public catalog with:

```bash
python scripts/build_strategy_catalog.py --source "/absolute/path/to/期权策略汇总表.xlsx"
```

The script will:

- Read the local `.xlsx`
- Extract strategy names, risk levels, Greek characteristics, and profit/loss key points
- Derive the tags and summaries the public interface needs
- Write the output to `data/strategy_catalog.json`

## Open-source boundaries

- This repository contains no original e-books, original private spreadsheets, or files from restricted sources.
- `data/strategy_catalog.json` keeps only strategy names, structured tags, and brief descriptions we generated.
- Sample data in the repository is fictional/synthetic; no real market data is distributed. The verification cards do not download, cache, or upload market data.
- This project is for learning, research, and interface demonstration only. It does not constitute investment advice.

## Possible next steps

- Connect real-time option chains and implied volatility data
- Add payoff diagrams and Greeks visualization
- Add strategy comparison and combination builders
- Add tiered recommendation logic for retail and institutional users
