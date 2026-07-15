# GoldTrade AI

GoldTrade AI is a MetaTrader 5 trading platform built by extending the Freqtrade codebase instead of rewriting it.

The goal of this fork is to keep the parts that already work well:

- Strategy engine
- Backtesting engine
- Logging
- Database layer
- Docker
- Telegram
- Configuration system
- CLI
- Scheduler

and replace the broker-facing pieces with an MT5-oriented stack for XAUUSD.

## Target Architecture

```text
MT5 Broker
SMC Engine
Account Manager
Trade Manager
Backtest
Telegram
```

## Defaults

- Broker: XM
- Platform: MetaTrader 5
- Symbol: `XAUUSD`
- Timeframe: `M5`
- Strategy: SMC + ICT
- Database: PostgreSQL 18

## Supported Accounts

The first release is designed for multi-account management:

- XM Account #1
- XM Account #2
- Exness Account #1
- IC Markets Account #1

Accounts, signals, positions, daily statistics and settings are persisted in PostgreSQL.
The existing Freqtrade `trades` table is reused for compatibility with the backtesting and reporting stack.

## Confluence Model

GoldTrade AI scores trade setups using:

- Market Structure: HH, HL, LH, LL, BOS, CHOCH, MSS
- Liquidity: Equal High, Equal Low, Sweep High, Sweep Low
- SMC: Order Block, Fair Value Gap, Breaker Block
- ICT: OTE, AMD, London Killzone, New York Killzone, Premium, Discount

Only setups with a confluence score of `80+` are eligible.

## Risk Defaults

- Balance: `100 USD`
- Lot size: `0.01`
- Daily loss limit: `5 USD`
- Max drawdown: `5%`
- Max trades/day: `3`
- Consecutive losses: `2`
- Risk/reward: `1:2`

When a risk limit is hit, trading is disabled.

## API

The dashboard API exposes:

- `GET /api/v1/accounts`
- `GET /api/v1/signals`
- `GET /api/v1/positions`
- `GET /api/v1/statistics`
- `POST /api/v1/bot/start`
- `POST /api/v1/bot/stop`

## Backtesting

Backtesting remains available through the existing Freqtrade engine.
Recommended baseline:

- Symbol: `XAUUSD`
- Timeframe: `5m`
- Trades: `1000+`
- Outputs:
  - Win rate
  - Profit factor
  - Sharpe ratio
  - Max drawdown

## Quick Start

1. Copy `.env.example` to `.env`.
2. Update the PostgreSQL password and MT5 account credentials.
3. Start PostgreSQL and the application with Docker Compose.
4. Open the FastAPI dashboard and review signals, positions and statistics.

## Project Layout

```text
goldtrade/
    brokers/mt5/
    strategies/smc/
    strategies/ict/
    engines/
    account_manager/
    trade_manager/
    dashboard/
    persistence/
    runtime/
```

## Notes

- The repo keeps the Freqtrade package intact for compatibility and reuse.
- The `goldtrade` CLI entrypoint is added alongside the legacy `freqtrade` entrypoint.
- MT5 live trading requires the `MetaTrader5` Python package and a Windows-compatible terminal session.

