from goldtrade.engines.risk import RiskEngine, RiskLimits, RiskState


def test_risk_engine_disables_on_daily_loss():
    engine = RiskEngine(RiskLimits(daily_loss=5.0))
    decision = engine.evaluate(RiskState(daily_profit=-5.1))
    assert not decision.allowed
    assert decision.disabled
    assert "Daily loss" in (decision.reason or "")


def test_risk_engine_disables_on_consecutive_losses():
    engine = RiskEngine(RiskLimits(consecutive_loss=2))
    decision = engine.evaluate(RiskState(consecutive_losses=2))
    assert not decision.allowed
    assert decision.disabled

