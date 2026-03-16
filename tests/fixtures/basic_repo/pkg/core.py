import ctypes


def greet(name: str) -> str:
    return f"hello {name}"


class Greeter:
    def __init__(self) -> None:
        self.state = "idle"

    def greet(self, name: str) -> str:
        self.state = "running"
        return greet(name)


def use_ctypes() -> None:
    lib = ctypes.CDLL("libssl.so")
    lib.SSL_read
