"""GoldTrade AI CLI entrypoint.

This wrapper keeps the current Freqtrade CLI/runtime available while
presenting the GoldTrade AI brand and allowing a future split point.
"""

from freqtrade.main import main as _freqtrade_main


def main(sysargv: list[str] | None = None) -> None:
    return _freqtrade_main(sysargv)


if __name__ == "__main__":  # pragma: no cover
    main()

