"""
api.py — OpenWeatherMap API helpers
====================================
Fetches weather data and PM2.5 reference for NIT Hamirpur.
Free tier: 1000 calls/day.

Setup:
  1. Sign up: https://openweathermap.org/api
  2. Set key:
     Windows:  set OWM_API_KEY=your_key_here
     Linux:    export OWM_API_KEY=your_key_here
"""

import os
import sys

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

LATITUDE = 31.7082
LONGITUDE = 76.5271
LOCATION_NAME = "NIT Hamirpur, HP"

OWM_BASE_URL = "https://api.openweathermap.org/data/2.5"


def get_api_key(args_key=None):
    """Get OpenWeatherMap API key from argument or environment."""
    key = "d2d7ad4e588b128f53f9a776d8e39985"
    if not key:
        print("=" * 60)
        print("  OpenWeatherMap API key required!")
        print()
        print("  1. Sign up free: https://openweathermap.org/api")
        print("  2. Then either:")
        print("     set OWM_API_KEY=your_key_here  (Windows)")
        print("     export OWM_API_KEY=your_key_here (Linux)")
        print("     or pass --api-key your_key_here")
        print("=" * 60)
        sys.exit(1)
    return key


def fetch_weather(api_key, lat=LATITUDE, lon=LONGITUDE):
    """
    Fetch current weather from OpenWeatherMap.

    Returns:
        dict with temperature, humidity, pressure — or None on failure.
    """
    if not HAS_REQUESTS:
        return None

    try:
        url = f"{OWM_BASE_URL}/weather"
        params = {
            "lat": lat, "lon": lon,
            "appid": api_key,
            "units": "metric"
        }
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        return {
            "temperature": data["main"]["temp"],
            "humidity":    data["main"]["humidity"],
            "pressure":    data["main"]["pressure"],
        }

    except Exception as e:
        print(f"  [WARN] Weather API failed: {e}")
        return None


def fetch_pm25(api_key, lat=LATITUDE, lon=LONGITUDE):
    """
    Fetch current PM2.5 from OpenWeatherMap Air Pollution API.

    Returns:
        float (PM2.5 in µg/m³) — or None on failure.
    """
    if not HAS_REQUESTS:
        return None

    try:
        url = f"{OWM_BASE_URL}/air_pollution"
        params = {
            "lat": lat, "lon": lon,
            "appid": api_key,
        }
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        components = data["list"][0]["components"]
        pm25 = components.get("pm2_5", None)

        aqi = data["list"][0]["main"]["aqi"]
        aqi_labels = {1: "Good", 2: "Fair", 3: "Moderate",
                      4: "Poor", 5: "Very Poor"}

        if pm25 is not None:
            print(f"  [API] PM2.5 = {pm25:.1f} µg/m³  "
                  f"(AQI: {aqi} - {aqi_labels.get(aqi, '?')})")

        return pm25

    except Exception as e:
        print(f"  [WARN] Air Pollution API failed: {e}")
        return None