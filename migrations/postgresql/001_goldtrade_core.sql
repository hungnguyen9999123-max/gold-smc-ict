-- GoldTrade AI PostgreSQL schema extension
-- Reuses the existing Freqtrade trades table and adds GoldTrade-specific entities.

CREATE TABLE IF NOT EXISTS accounts (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    broker VARCHAR(50) NOT NULL DEFAULT 'XM',
    platform VARCHAR(50) NOT NULL DEFAULT 'MetaTrader 5',
    login VARCHAR(64),
    server VARCHAR(120),
    currency VARCHAR(10) NOT NULL DEFAULT 'USD',
    balance DOUBLE PRECISION NOT NULL DEFAULT 0,
    equity DOUBLE PRECISION NOT NULL DEFAULT 0,
    drawdown DOUBLE PRECISION NOT NULL DEFAULT 0,
    risk_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_accounts_broker_name UNIQUE (broker, name)
);

CREATE TABLE IF NOT EXISTS signals (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    symbol VARCHAR(25) NOT NULL DEFAULT 'XAUUSD',
    timeframe VARCHAR(10) NOT NULL DEFAULT '5m',
    direction VARCHAR(10) NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    htf_bias VARCHAR(20),
    session VARCHAR(32),
    status VARCHAR(20) NOT NULL DEFAULT 'new',
    reason VARCHAR(255),
    metadata JSONB,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS positions (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    symbol VARCHAR(25) NOT NULL,
    side VARCHAR(10) NOT NULL,
    volume DOUBLE PRECISION NOT NULL DEFAULT 0,
    entry_price DOUBLE PRECISION NOT NULL DEFAULT 0,
    stop_loss DOUBLE PRECISION,
    take_profit DOUBLE PRECISION,
    floating_pnl DOUBLE PRECISION NOT NULL DEFAULT 0,
    broker_ticket VARCHAR(100),
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB
);

CREATE TABLE IF NOT EXISTS daily_statistics (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    stat_date DATE NOT NULL,
    starting_balance DOUBLE PRECISION NOT NULL DEFAULT 0,
    ending_balance DOUBLE PRECISION NOT NULL DEFAULT 0,
    daily_profit DOUBLE PRECISION NOT NULL DEFAULT 0,
    win_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
    drawdown DOUBLE PRECISION NOT NULL DEFAULT 0,
    trades_count INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    consecutive_losses INTEGER NOT NULL DEFAULT 0,
    metadata JSONB,
    CONSTRAINT uq_daily_statistics_account_date UNIQUE (account_id, stat_date)
);

CREATE TABLE IF NOT EXISTS settings (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    scope VARCHAR(50) NOT NULL DEFAULT 'global',
    key VARCHAR(100) NOT NULL,
    value JSONB,
    is_secret BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_settings_scope_key_account UNIQUE (scope, key, account_id)
);

