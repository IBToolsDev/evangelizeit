# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A people provider for tests: it answers as churchit would through ibt_people_provider."""

TITLE = "Test People App"
INTERFACE = 1

AGES: dict[str, str | None] = {}


def get_age_status(user: str) -> str | None:
	return AGES.get(user)


def get_palette_style() -> str:
	return "<style>:root { --test-palette: 1; }</style>"


def get_nearby_churches(latitude: float, longitude: float, limit: int = 5) -> list[dict]:
	return [{"name": "test-church", "title": "Test Church", "distance_km": 1.5}][:limit]
