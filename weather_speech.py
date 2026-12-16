"""Russian speech rendering for the two forecast formats in current_info."""
import re

_MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
_DAYS = ("нулевого первого второго третьего четвёртого пятого шестого седьмого восьмого девятого "
         "десятого одиннадцатого двенадцатого тринадцатого четырнадцатого пятнадцатого "
         "шестнадцатого семнадцатого восемнадцатого девятнадцатого двадцатого").split()
_CITIES = dict(zip(
    "Саратов Энгельс Москва Санкт-Петербург Самара Казань Сочи Екатеринбург Новосибирск Владивосток".split(),
    "Саратове Энгельсе Москве Санкт-Петербурге Самаре Казани Сочи Екатеринбурге Новосибирске Владивостоке".split()
))
_UNITS = [
    ("ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать "
     "четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать").split(),
    ("нуля одного двух трёх четырёх пяти шести семи восьми девяти десяти одиннадцати двенадцати тринадцати "
     "четырнадцати пятнадцати шестнадцати семнадцати восемнадцати девятнадцати").split()
]
_TENS = [
    "_ _ двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split(),
    "_ _ двадцати тридцати сорока пятидесяти шестидесяти семидесяти восьмидесяти девяноста".split()
]


def number(value, genitive=False):
    n = abs(value)
    if n < 20:
        word = _UNITS[genitive][n]
    elif n < 100:
        word = _TENS[genitive][n//10]
        if n % 10:
            word += " " + _UNITS[genitive][n%10]
    else:
        word = str(n)
    return ("минус " if value < 0 else "") + word


def form(n, one, few, many):
    n = abs(n)
    if 11 <= n % 100 <= 14:
        return many
    return one if n%10 == 1 else few if n%10 in (2,3,4) else many


def temperature(n):
    return number(n) + " " + form(n,"градус","градуса","градусов") + " Цельсия"


def forecast_speech(text):
    """Keep written dates, attribution and exact precipitation in the displayed answer."""
    city, _, body = text.partition(". ")
    if city not in _CITIES:
        return text
    place = "в " + _CITIES[city]
    body = body.replace("−","-").replace("°С","°C")
    tomorrow = re.match(r"Завтра, (\d\d)\.(\d\d), от ([+-]?\d+) до ([+-]?\d+) °C\.",body)
    if tomorrow:
        day,month,low,high = map(int,tomorrow.groups())
        if not (1 <= day <= 31 and 1 <= month <= 12):
            return text
        when = (_DAYS[day] if day<=20 else "тридцатого" if day==30 else
                ("двадцать " if day<30 else "тридцать ") + _DAYS[day%10])
        low,high = sorted((low,high))
        if low == high:
            degrees = temperature(low)
        else:
            unit = form(high,"градуса","градусов","градусов")
            degrees = f"от {number(low,True)} до {number(high,True)} {unit} Цельсия"
        return f"Завтра, {when} {_MONTHS[month-1]}, {place} будет {degrees}."
    current = re.match(r"Прогноз на (\d\d):00 по местному времени: ([+-]?\d+) °C, ветер (\d+) м/с\.",body)
    if not current:
        return text
    hour,temp,wind = map(int,current.groups())
    when = "полночь" if hour==0 else "полдень" if hour==12 else number(hour)+" "+form(hour,"час","часа","часов")
    reply = f"Прогноз на {when} по местному времени. В {_CITIES[city]} {temperature(temp)}. "
    reply += (f"Ветер {number(wind)} {form(wind,'метр','метра','метров')} в секунду." if wind else "Безветренно.")
    rain = re.search(r"ближайший час — (\d+(?:\.\d+)?) мм",body)
    if rain:
        reply += " В ближайший час " + ("возможны осадки." if float(rain[1]) else "осадков не ожидается.")
    return reply
