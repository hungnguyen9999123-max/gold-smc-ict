import MetaTrader5 as mt5


if not mt5.initialize():
    print("MT5 init failed")
    quit()


print("MT5 connected")


symbol = "GOLD"

info = mt5.symbol_info(symbol)

print("SYMBOL INFO:")
print(info)


rates = mt5.copy_rates_from_pos(
    symbol,
    mt5.TIMEFRAME_M5,
    0,
    10
)


print("RATES:")
print(rates)

print("COUNT:")
print(len(rates))


mt5.shutdown()