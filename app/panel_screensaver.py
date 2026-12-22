"""The idle clock, and keeping the forecast fresh."""

import datetime
from time import monotonic
import weather as weather_data


class PanelScreensaver:
    def now(self):
        return datetime.datetime.now()

    def saver_view(self):
        """The idle clock, and the two ways back. Touching anywhere opens Home."""
        bottom = self.fixed(self.body, height=64, side="bottom", fill="x", padx=64, pady=(0, 40))
        self.label(bottom, "Touch anywhere for the lights", "heading").pack(side="left")
        tour = self.button(self.fixed(bottom, 240, side="right", fill="y"), "Room tour", lambda: self.return_from_idle("tour"))
        tour._wake_to = "tour"
        tour.pack(fill="both", expand=True)
        self.painting = self.paint(self.body, self.describe("saver"))
        self.painting.frame.pack(fill="both", expand=True, padx=64, pady=(56, 40))

    def start_weather(self):
        if self.args.weather_latitude is not None and monotonic() - self.weather_checked >= 900:
            self.weather_checked = monotonic()
            self.forecast.start(self.args.weather_latitude, self.args.weather_longitude, self.args.timezone)

    def poll_weather(self):
        answer = self.forecast.take()
        if answer is None:
            return
        try:
            if answer[1]:
                raise ValueError(answer[1])
            self.weather_reading = weather_data.validate(answer[0])
        except (ValueError, KeyError, TypeError):
            self.weather_refresh_failed = True
            return
        self.weather_good, self.weather_refresh_failed = monotonic(), False

    def weather_is_earlier(self):
        data = self.weather_reading
        if not data:
            return False
        today = datetime.date.today().isoformat()
        return bool(
            self.weather_refresh_failed
            or self.weather_good is None
            or monotonic() - self.weather_good > 1800
            or any(data[key][:10] != today for key in ("model_time", "sunrise", "sunset"))
        )
