import unittest
from weather_speech import forecast_speech


class ForecastTests(unittest.TestCase):
    def test_dates(self):
        for day in range(1,32):
            result = forecast_speech(f"Саратов. Завтра, {day:02}.07, от -12 до -7 °C.")
            self.assertNotRegex(result,r"[\d°]")
            self.assertIn("от минус двенадцати до минус семи градусов Цельсия",result)
            if day == 21:
                self.assertIn("двадцать первого июля",result)

    def test_cases(self):
        for n,expected in [(1,"один градус"),(-2,"минус два градуса"),(11,"одиннадцать градусов"),(21,"двадцать один градус"),(0,"ноль градусов")]:
            result=forecast_speech(f"Москва. Прогноз на 10:00 по местному времени: {n} °C, ветер 3 м/с. Осадки за ближайший час — 0.3 мм. Обновлено 21.07 в 09:00.")
            self.assertIn(expected+" Цельсия",result)
            self.assertIn("три метра в секунду",result)
            self.assertIn("возможны осадки",result)
            self.assertNotRegex(result,r"[\d°]")

    def test_range(self):
        for bounds,expected in [("-7 до -12","от минус двенадцати до минус семи градусов"),("-3 до 1","до одного градуса"),("-0 до 0","ноль градусов")]:
            self.assertIn(expected,forecast_speech(f"Казань. Завтра, 31.12, от {bounds} °C."))

    def test_other(self):
        self.assertEqual(forecast_speech("Версия 2.0."),"Версия 2.0.")
