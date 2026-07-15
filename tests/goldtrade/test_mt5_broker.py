from goldtrade.brokers.mt5.broker import MT5Broker


def test_mt5_broker_simulation_buy_and_close():
    broker = MT5Broker(account_name="XM Account #1", simulate=True)
    assert broker.connect() is True
    balance = broker.get_balance()
    assert balance["balance"] == 100.0
    order = broker.buy()
    assert order.success is True
    assert order.ticket == 1
    assert len(broker.get_positions()) == 1
    close = broker.close(order.ticket)
    assert close.success is True
    assert len(broker.get_positions()) == 0

