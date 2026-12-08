from langchain.tools import tool
import requests
import wikipedia
import os
from tavily import TavilyClient


# TOOL 1: CALCULATOR
@tool
def calculator(expression: str) -> str:
    """Calculate mathematical expressions."""

    return str(eval(expression))


# TOOL 2: DYNAMIC WEATHER
@tool
def get_weather(city: str) -> str:
    """Get current weather information for any city."""

    # Find city coordinates
    geo_url = "https://geocoding-api.open-meteo.com/v1/search"

    geo_params = {
        "name": city,
        "count": 1,
        "language": "en",
        "format": "json"
    }

    geo_response = requests.get(
        geo_url, params=geo_params, timeout=10
    )
    geo_response.raise_for_status()

    geo_data = geo_response.json()

    if not geo_data.get("results"):
        return f"City not found: {city}"

    location = geo_data["results"][0]

    latitude = location["latitude"]
    longitude = location["longitude"]

    # Get weather
    weather_url = "https://api.open-meteo.com/v1/forecast"

    weather_params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature",
        "timezone": "auto"
    }

    weather_response = requests.get(
        weather_url, params=weather_params, timeout=10
    )
    weather_response.raise_for_status()

    current = weather_response.json()["current"]

    return (
        f"City: {location['name']}\n"
        f"Country: {location.get('country', 'Unknown')}\n"
        f"Temperature: {current['temperature_2m']}°C\n"
        f"Feels like: {current['apparent_temperature']}°C\n"
        f"Humidity: {current['relative_humidity_2m']}%"
    )


# TOOL 3: WIKIPEDIA SEARCH
@tool
def wikipedia_search(query: str) -> str:
    """Search Wikipedia for information about a topic."""

    try:
        result = wikipedia.summary(
            query,
            sentences=4,
            auto_suggest=True
        )

        return result

    except wikipedia.exceptions.DisambiguationError as error:
        return f"Multiple results found. Please be more specific: {error.options[:5]}"

    except wikipedia.exceptions.PageError:
        return "No Wikipedia page found for this topic."

    except Exception as error:
        return f"Wikipedia error: {error}"


# TOOL 4: WEB SEARCH
@tool
def web_search(query: str) -> str:
    """Search the internet for recent information."""

    api_key = os.getenv("TAVILY_API_KEY")

    if not api_key:
        return "Tavily API key is missing."

    client = TavilyClient(api_key=api_key)

    response = client.search(
        query=query,
        max_results=5
    )

    results = []

    for item in response["results"]:
        results.append(
            f"Title: {item['title']}\n"
            f"Content: {item['content']}\n"
            f"URL: {item['url']}"
        )

    return "\n\n".join(results)


# TOOL 5: TEXT FILE READER
@tool
def read_text_file(filename: str) -> str:
    """Read a text file from the project's files folder."""

    base_dir = os.path.abspath("files")
    file_path = os.path.abspath(
        os.path.join(base_dir, filename)
    )

    # Prevent accessing files outside the files folder
    if os.path.commonpath([base_dir, file_path]) != base_dir:
        return "Invalid file path."

    if not os.path.isfile(file_path):
        return "File not found."

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            return file.read()[:10000]

    except Exception as error:
        return f"File reading error: {error}"