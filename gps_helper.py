import gps

gpsd = gps.gps("localhost", "2947")

def get_current_position():
    gpsd.next()
    lat = gpsd.fix.latitude
    lon = gpsd.fix.longitude
    return lat, lon
