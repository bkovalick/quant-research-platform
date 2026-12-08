SIGNALS_REGISTRY: dict[str, type] = {}

def register_signal(key: str, labe: str, config_keys: tuple[str, ...] = ()):
    def decorator(cls):
        SIGNALS_REGISTRY[key] = cls
        return cls
    return decorator