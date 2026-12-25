import unittest
from calculator import add, divide, countdown

class CalculatorTest(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_divide(self):
        self.assertEqual(divide(8, 2), 4)

    def test_countdown(self):
        self.assertEqual(list(countdown(3)), [3, 2, 1])
