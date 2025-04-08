from datetime import datetime

now = int(datetime.now().strftime("%H%M%S"))
_start = int('091200')
_end   = int('232500')

if now > _start and now < _end:
    print("now={} > start={}".format(now, _start))
    print("now={} < end  ={}".format(now, _end))
