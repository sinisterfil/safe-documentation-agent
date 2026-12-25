"""A small calculator used for the live demonstration."""

def add(a, b):
    return a + b

def divide(a, b):
    if b == 0:
        raise ValueError("b must not be zero")
    return a / b

def identity(value):
    return value

def countdown(n):
    while n > 0:
        yield n
        n -= 1

class Calculator:
    def subtract(self, a, b):
        return a - b

def documented(value):
    """Return the provided value."""
    return value
