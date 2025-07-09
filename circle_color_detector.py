import cv2
import numpy as np
from colors import colors



class CircleColorDetector:
    def __init__(self):
        self.white_balance = {'red': 0, 'green': 0, 'blue': 0}
        self.circle_center = None
        self.circle_radius = 0
        self.lower_color_thresholds = (0, 0, 0)
        self.upper_color_thresholds = (255, 255, 255)

    def calibrate(self, frame):
        # Select circle using mouse clicks
        clone = frame.copy()

        def mouse_callback(event, x, y, flags, params):
            if event == cv2.EVENT_LBUTTONDOWN:
                self.circle_center = (x, y)

        cv2.namedWindow("Calibrate")
        cv2.setMouseCallback("Calibrate", mouse_callback)
        cv2.imshow("Calibrate", clone)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

        self.circle_radius = 10  # Set circle radius to desired value
        self.adjust_thresholds(frame,
                               (self.white_balance['blue'], self.white_balance['green'], self.white_balance['red']))

    def adjust_thresholds(self, frame, white_balance):
        self.white_balance = {'red': white_balance[2], 'green': white_balance[1], 'blue': white_balance[0]}

        # Find the average color within the circle
        average_color_within_circle = self.get_average_color_within_circle(frame, self.circle_center[0],
                                                                           self.circle_center[1], self.circle_radius)

        # Adjust the color thresholds based on the average color within the circle and the white balance values
        b, g, r = average_color_within_circle
        b_diff = abs(b - self.white_balance['blue'])
        g_diff = abs(g - self.white_balance['green'])
        r_diff = abs(r - self.white_balance['red'])
        self.lower_color_thresholds = (max(0, b - b_diff), max(0, g - g_diff), max(0, r - r_diff))
        self.upper_color_thresholds = (min(255, b + b_diff), min(255, g + g_diff), min(255, r + r_diff))

    def get_color_name(self, color_rgb):
        color_diffs = []
        for color in colors:
            diff = sum([abs(color[i + 3] - color_rgb[i]) for i in range(3)])
            color_diffs.append((color[0], diff))

        min_diff_color = min(color_diffs, key=lambda x: x[1])
        return min_diff_color[0], color_rgb

    def get_average_color_within_circle(self, frame, x, y, r):
        circle_mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        cv2.circle(circle_mask, (x, y), r, (255, 255, 255), -1)
        circle = cv2.bitwise_and(frame, frame, mask=circle_mask)
        mask_pixels = cv2.countNonZero(circle_mask)
        if mask_pixels == 0:
            return (0, 0, 0)
        circle_sum = cv2.sumElems(circle)
        circle_sum = np.array(circle_sum)
        average_color = tuple(map(lambda x: int(x / mask_pixels), circle_sum))
        return average_color

    def detect_color(self, frame):
        # Apply color thresholding
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, self.lower_color_thresholds, self.upper_color_thresholds)

        # Apply morphological operations to remove noise
        kernel = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        # Find contours in the mask and select the largest one
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            largest_contour = max(contours, key=cv2.contourArea)
            (x, y), radius = cv2.minEnclosingCircle(largest_contour)
            self.circle_center = (int(x), int(y))
            self.circle_radius = int(radius)
            average_color_within_circle = self.get_average_color_within_circle(frame, self.circle_center[0],
                                                                               self.circle_center[1],
                                                                               self.circle_radius)
            color_name, color_rgb = self.get_color_name(average_color_within_circle)
            # Display the color name on the frame
            cv2.putText(frame, color_name, (frame.shape[1] // 40, frame.shape[0] - 180), cv2.FONT_HERSHEY_TRIPLEX, 3.75,
                        (38, 181, 181), 6)
        else:
            self.circle_center = None
            self.circle_radius = 0
            color_name, color_rgb = None, None

        return color_name, color_rgb
