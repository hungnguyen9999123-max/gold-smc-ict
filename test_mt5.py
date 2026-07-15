import MetaTrader5 as mt5

print(
    "Initialize:",
    mt5.initialize(
        path=r"C:\Program Files\MetaTrader 5\terminal64.exe"
    )
)

print(
    "Login:",
    mt5.login(
        336658388,
        password="Hung25488@",
        server="XMGlobal-MT5 9"
    )
)

print("\nAccount Info:")
print(mt5.account_info())

mt5.shutdown()