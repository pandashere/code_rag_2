from .core import Greeter


def run(name: str) -> str:
    greeter = Greeter()
    result = greeter.greet(name)
    return result
