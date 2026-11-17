from dataclasses import dataclass


@dataclass(frozen=True)
class MenuItem:
    """Пункт меню: підпис на екрані та дія, яку він запускає."""
    label: str
    action: str
