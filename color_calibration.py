

class CircleColorDetector:
    def __init__(self, circle_radius=50, hsv_lower=None, hsv_upper=None):
        self.circle_radius = circle_radius
        self.hsv_lower = hsv_lower if hsv_lower is not None else (0, 0, 0)
        self.hsv_upper = hsv_upper if hsv_upper is not None else (179, 255, 255)
        self.last_color_name = None
        self.white_balance = {'red': 0, 'green': 0, 'blue': 0}

    def detect(self, frame, x, y):
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, self.hsv_lower, self.hsv_upper)
        contours, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

        if len(contours) == 0:
            return None

        contour = max(contours, key=cv2.contourArea)
        ((x, y), radius) = cv2.minEnclosingCircle(contour)

        if radius < self.circle_radius:
            return None

        circle_mask = np.zeros(mask.shape, dtype=np.uint8)
        cv2.circle(circle_mask, (int(x), int(y)), int(radius), 255, -1)
        average_color_within_circle = cv2.mean(frame, mask=circle_mask)[:3]
        self.adjust_thresholds(average_color_within_circle)
        color_name = self.get_color_name(average_color_within_circle)

        green = (0, 255, 0)
        cv2.circle(frame, (int(x), int(y)), int(radius), green, thickness=2)

        if color_name is not None:
            self.last_color_name = color_name

        return color_name

    def get_color_name(self, color):
        closest_color = min(colors,
                            key=lambda x: sum([abs(x[3] - color[2]), abs(x[4] - color[1]), abs(x[5] - color[0])]))
        return closest_color[0], closest_color[3:]

    def calibrate(self, frame):
        b, g, r = cv2.split(frame)
        self.white_balance['red'] = np.mean(r)
        self.white_balance['green'] = np.mean(g)
        self.white_balance['blue'] = np.mean(b)
        self.adjust_thresholds((self.white_balance['blue'], self.white_balance['green'], self.white_balance['red']))

    def adjust_thresholds(self, color):
        b, g, r = color
        b_diff = abs(b - self.white_balance['blue'])
        g_diff = abs(g - self.white_balance['green'])
        r_diff = abs(r - self.white_balance['red'])
        self.hsv_lower = (max(0, self.hsv_lower[0] - b_diff), max(0, self.hsv_lower[1] - g_diff), max(0, self.hsv_lower[2] - r_diff))
        self.hsv_upper = (min(179, self.hsv_upper[0] + b_diff), min(255, self.hsv_upper[1] + g_diff), min(255, self.hsv_upper[2] + r_diff))

        return (self.hsv_lower, self.hsv_upper)
