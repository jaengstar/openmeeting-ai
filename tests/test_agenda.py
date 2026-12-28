import unittest

from ko_meeting import agenda
from tools.verify_stt import normalize


class Facts(unittest.TestCase):
    def test_equal_amounts_in_different_scripts(self):
        pattern = list(agenda())[20][1]
        for text in ("이천만 원", "2천만 원", "2,000만원"):
            self.assertRegex(normalize(text), pattern)

    def test_substring_of_higher_amount_is_not_a_hit(self):
        pattern = list(agenda())[2][1]
        for text in ("이백만 원", "2백만 원", "1,100만원"):
            self.assertNotRegex(normalize(text), pattern)

    def test_reversed_date_is_not_a_hit(self):
        pattern = list(agenda())[1][1]
        self.assertNotRegex(normalize("목요일에서 월요일로"), pattern)
