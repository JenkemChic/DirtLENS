import cv2
import numpy as np
import time
import serial
import gps
from circle_color_detector import CircleColorDetector

gpsd = gps.gps("localhost", "2947")

def get_current_position():
    gpsd.next()
    lat = gpsd.fix.latitude
    lon = gpsd.fix.longitude
    return lat, lon

def click_event(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        frame = param['frame']
        color_detector = param['color_detector']
        color_name, color_rgb = color_detector.detect_color(frame)

        if color_name:
            # Display the color name on the frame
            cv2.putText(frame, color_name, (frame.shape[1] // 40, frame.shape[0] - 180), cv2.FONT_HERSHEY_TRIPLEX, 3.75,
                        (38, 181, 181), 6)

        # Retrieve GPS data and display it on the screen
        try:
            lat, long = get_current_position()
            gps_info = f"Latitude: {lat:.6f}  Longitude: {long:.6f}"
        except Exception as e:
            print(f"Failed to retrieve GPS data: {e}")
            gps_info = "GPS data unavailable"
        cv2.putText(frame, gps_info, (frame.shape[1] - 600, 70), cv2.FONT_HERSHEY_TRIPLEX, 1.5, (255, 255, 255), 2)

        cv2.imshow('frame', frame)
        time.sleep(2)


cap = cv2.VideoCapture(0)
cv2.namedWindow('frame')
color_detector = CircleColorDetector()
cv2.setMouseCallback('frame', click_event, param={'frame': None, 'color_detector': color_detector})

while True:
    ret, frame = cap.read()
    cv2.imshow('frame', frame)
    cv2.setMouseCallback('frame', click_event, param={'frame': frame, 'color_detector': color_detector})

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
