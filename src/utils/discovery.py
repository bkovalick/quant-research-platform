import importlib
import pkgutil


def import_submodules(package_name: str) -> None:
    """Import every module in a package, so classes that register themselves on import
    (with a decorator) are registered without anything having to name them."""
    package = importlib.import_module(package_name)
    for module in pkgutil.iter_modules(package.__path__):
        importlib.import_module(f"{package_name}.{module.name}")
